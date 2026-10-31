#!/usr/bin/env python3
"""Live execution layer (real orders on Polymarket CLOB) -- CTF Exchange v2.

SAFETY
------
* Default mode is `--dry-run`: it builds the exact order intents and prints
  them; it never signs or sends anything.
* `--live` additionally requires `--confirm-live` AND explicit PRIVATE_KEY and
  POLY_FUNDER (or their official aliases).  Without them it refuses.
* Orders are posted `post_only=True`: never cross the spread, so we always earn
  the maker side (takers pay 5% on these markets; makers pay 0).

WHY THE OFFICIAL SDK
--------------------
Weather markets are neg-risk and now settle on the **CTF Exchange v2**
(`0xe2222d27...`, EIP-712 domain version "2", collateral **pUSD**).  The old
`py-clob-client` is ARCHIVED upstream ("no longer functional"), still signs for
the DEAD v1 exchange (`0xC5d563A3...`) with the old 13-field Order, and so
cannot place a single order on these markets (see FINDINGS §51).

This module therefore uses the official `polymarket-client` SDK
(Polymarket/py-sdk) for signing / posting / merging / redeeming.
`scripts/exchange_v2.py` is kept as an independent, on-chain-verified reference
for the v2 order format and is used by `--sign-check` to cross-validate the SDK.

What it does per cycle (same quoting logic as shadow.py):
  1. read the latest recorded books, weather p_yes, universe
  2. build inventory from the account's REAL positions
  3. DETECT NEW FILLS and, for each one, cancel the opposite leg's resting
     quotes for that condition -- the live half of the §36 pair-cap invariant:
     a leg that fills must never let a stale opposite quote complete a pair > $1
  4. compute target quotes (quote_engine, weather gating, pair completion)
  5. cancel open orders that are no longer wanted
  6. place the wanted quotes as GTC limit buys (maker, post_only)
  7. (optional) merge complete sets back to USDC, and redeem resolved markets

All traffic goes through the SOCKS5 proxy (ALL_PROXY env), because this host
blackholes *.polymarket.com.
"""
import os, sys, json, math, time, argparse, inspect, uuid, re
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ctf                 # CTF/NegRiskAdapter constants + wcol position ids
import exchange_v2 as x2   # independent on-chain-verified v2 order reference
import live_ledger
import pmlib               # unique-tmp atomic JSON writes

HOST = "https://clob.polymarket.com"
DATA_API = "https://data-api.polymarket.com"
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
LIVE_TX_POLL_S = 1.0
LIVE_TX_MAX_WAIT_S = 15.0
for _k in ('ALL_PROXY', 'all_proxy', 'HTTPS_PROXY', 'https_proxy'):
    os.environ.setdefault(_k, PROXY)

CFG = dict(size=20, min_size=5, min_edge=0.01, tick=0.001, improve=1,
           min_vol24=25, max_spread=0.15, mid_tol=0.02, min_p_side=0.02,
           max_quotes=250, max_exposure=2000.0, pair_complete_at_cap=False,
           ladder=0, book_keep=300, exclude_threshold=False)

STATE_PATH = os.environ.get('PM_LIVE_STATE', 'data/live_state.json')
# Set by --highest-only.  Quote generation lives in shadow.make_quotes, which
# reads shadow.CFG; apply_config() mirrors every override into that module.
HIGHEST_ONLY = False


# ---------------------------------------------------------------- client
def _env_private_key():
    """Accept both this repo's and the official SDK example's env name."""
    return (os.environ.get('PRIVATE_KEY')
            or os.environ.get('POLYMARKET_PRIVATE_KEY'))


def _env_funder():
    """Accept the repo alias and the official SDK's deposit-wallet name."""
    return (os.environ.get('POLY_FUNDER')
            or os.environ.get('POLYMARKET_DEPOSIT_WALLET'))


def live_environment():
    """Production SDK environment with a bounded on-chain wait.

    The SDK default is ``100 polls x 2s = 200s`` for a relayer transaction.
    A merge/redeem in that window would stop the 30-second cycle from running
    fill protection and quote maintenance.  Cap the wait at 15 seconds; a
    slower transaction becomes a pending ledger event and is recovered from
    wallet activity on a later cycle instead of being retried blindly.
    """
    from dataclasses import replace
    try:
        from polymarket._internal.environment import (
            get_environment_config, with_environment_config,
        )
        from polymarket.environments import PRODUCTION
    except ImportError as exc:
        raise RuntimeError(
            'installed polymarket-client does not expose the bounded relayer '
            'environment needed by the live desk; install 0.14.0'
        ) from exc

    config = get_environment_config(PRODUCTION)
    polls = max(1, int(round(LIVE_TX_MAX_WAIT_S / LIVE_TX_POLL_S)))
    bounded = replace(
        config,
        relayer_max_polls=polls,
        relayer_poll_frequency_ms=int(LIVE_TX_POLL_S * 1000),
    )
    return with_environment_config(PRODUCTION, config=bounded)


def build_client(live, credentials=None):
    """PublicClient for read-only; SecureClient (official SDK) for trading."""
    from eth_account import Account
    from polymarket import PublicClient, SecureClient
    if not live:
        return PublicClient()
    key = (_env_private_key() or '').strip()
    if not key:
        raise SystemExit("refusing to go live: set PRIVATE_KEY "
                         "(or POLYMARKET_PRIVATE_KEY)")
    if not re.fullmatch(r'(?:0x)?[0-9a-fA-F]{64}', key):
        raise SystemExit('refusing to go live: private key format is invalid')
    wallet = (_env_funder() or '').strip()
    if not wallet:
        raise SystemExit(
            'refusing to go live: set POLY_FUNDER (or '
            'POLYMARKET_DEPOSIT_WALLET) explicitly')
    if not re.fullmatch(r'0x[0-9a-fA-F]{40}', wallet):
        raise SystemExit('refusing to go live: funder address format is invalid')
    kwargs = dict(private_key=key, wallet=wallet)
    if credentials is not None:
        kwargs['credentials'] = credentials
    kwargs['environment'] = live_environment()
    client = SecureClient.create(**kwargs)
    expected_signer = Account.from_key(key).address
    actual_wallet = str(getattr(client, 'wallet', '') or '').strip()
    actual_signer = str(getattr(client, 'signer', '') or '').strip()
    if (not re.fullmatch(r'0x[0-9a-fA-F]{40}', actual_wallet)
            or actual_wallet.lower() != wallet.lower()):
        close = getattr(client, 'close', None)
        if callable(close):
            close()
        raise SystemExit(
            'refusing to go live: SDK client wallet does not match explicit '
            'POLY_FUNDER')
    if (not re.fullmatch(r'0x[0-9a-fA-F]{40}', actual_signer)
            or actual_signer.lower() != expected_signer.lower()):
        close = getattr(client, 'close', None)
        if callable(close):
            close()
        raise SystemExit(
            'refusing to go live: SDK client signer does not match the '
            'supplied private key')
    client._poly_weather_identity_evidence = dict(
        verified=True,
        wallet=actual_wallet.lower(),
        signer=actual_signer.lower(),
        expected_funder=wallet.lower(),
        expected_signer=expected_signer.lower(),
        source='secureclient_create',
    )
    return client


def client_identity_evidence(client):
    evidence = getattr(client, '_poly_weather_identity_evidence', None)
    if not isinstance(evidence, dict) or evidence.get('verified') is not True:
        raise ValueError('verified SDK client identity evidence is missing')
    for field in ('wallet', 'signer'):
        value = str(evidence.get(field) or '').strip()
        if not value:
            raise ValueError(f'SDK client identity {field} is invalid')
        evidence[field] = value.lower()
    return dict(evidence)


def record_client_identity(ledger, client):
    evidence = client_identity_evidence(client)
    wallet = str(getattr(ledger, 'wallet', '') or '').strip().lower()
    if wallet and evidence['wallet'] != wallet:
        raise ValueError('SDK client wallet does not match ledger wallet')
    return ledger.append(
        'client_identity', evidence,
        key=('client_identity', evidence['wallet'], evidence['signer']))


def _funder(client):
    """The wallet whose positions/fills we trade.

    Prefer an explicit POLY_FUNDER (the proxy/deposit wallet), else the wallet
    the client authenticated as (`client.wallet`), else the raw signer EOA.
    Using the signer EOA would be WRONG for a deposit/proxy wallet: positions
    live on the wallet, not on the EOA that controls it.
    """
    value = (_env_funder()
             or getattr(client, 'wallet', None)
             or getattr(client, 'signer', None))
    return str(value).strip() if value is not None else None


# ---------------------------------------------------------------- inventory
def sdk_items(res):
    """Iterate an SDK list endpoint down to its ITEMS.

    The official SDK returns `Paginator` objects whose `__iter__` yields `Page`
    objects -- NOT items (`Page.items` holds them).  Plain lists/tuples (tests,
    fakes, older clients) keep working, and an already-iterated list of Pages is
    flattened too.
    """
    if res is None:
        return []
    iter_items = getattr(res, 'iter_items', None)
    if callable(iter_items):
        return list(iter_items())
    out = []
    for r in res:
        if hasattr(r, 'has_more') and hasattr(r, 'items'):
            out.extend(r.items)          # a Page
        else:
            out.append(r)
    return out


def sdk_items_complete(res):
    """Flatten a paginator and reject a listing whose completeness is unknown.

    ``sdk_items`` intentionally tolerates ``None`` and truncated paginators for
    legacy callers.  Position inventory is different: a partial page looks like
    missing exposure.  The official SDK marks a depth-limited walk with
    ``limit_reached=True``; treat that as unknown rather than zero.
    """
    if res is None:
        raise ValueError('paginated listing returned no data')
    if isinstance(res, (list, tuple)):
        pages = list(res)
    else:
        try:
            pages = list(res)
        except TypeError as exc:
            raise ValueError('paginated listing is not iterable') from exc
    out = []
    page_count = 0
    for row in pages:
        if hasattr(row, 'items') and hasattr(row, 'has_more'):
            page_count += 1
            if getattr(row, 'limit_reached', False):
                raise ValueError('paginated listing is incomplete')
            # A page that still advertises another page cannot be the final
            # page.  Treating it as complete would silently omit exposure or
            # activity and let the desk trade from an incomplete snapshot.
            if getattr(row, 'has_more', False) and row is pages[-1]:
                raise ValueError('paginated listing is incomplete')
            out.extend(row.items)
        else:
            out.append(row)
    # Some SDK paginator implementations expose exhaustion metadata on the
    # paginator rather than each Page.  A depth-limited walk is not a complete
    # account listing even when the page objects themselves look terminal.
    if getattr(res, 'limit_reached', False):
        raise ValueError('paginated listing is incomplete')
    if getattr(res, 'has_more', False) and page_count:
        raise ValueError('paginated listing is incomplete')
    return out


def _list_account_trades(client, after=None):
    """List account trades, using the API timestamp filter when supported.

    The live cursor is held at the oldest non-terminal trade.  Querying from
    ``after - 1`` therefore keeps out-of-order pending confirmations visible
    while avoiding a full-history download on every 30-second cycle.  Fakes and
    older clients without the keyword keep the unfiltered behavior.
    """
    call = client.list_account_trades
    kwargs = {}
    if after is not None:
        try:
            params = inspect.signature(call).parameters.values()
            accepts = ('after' in inspect.signature(call).parameters
                       or any(p.kind == inspect.Parameter.VAR_KEYWORD
                              for p in params))
        except (TypeError, ValueError):
            accepts = True
        if accepts:
            kwargs['after'] = str(int(after))
    return sdk_items_complete(call(**kwargs))


def fetch_positions(client, user=None, page_size=100, tokens=None):
    """Open positions for `user` (SDK paginator -> items).

    Quote inventory must exclude resolved/redeemable history.  The paper desk
    zeros a position as soon as settlement is booked; including a REDEEMABLE
    row here would keep quoting a dead market and overstate inventory until the
    next on-chain redeem.  Mergeable positions are still reported as OPEN, so
    they remain available to the merge path.
    """
    rows = sdk_items_complete(client.list_positions(
        user=user, status='OPEN', page_size=page_size))
    if tokens is None:
        return rows
    wanted = {str(token) for token in tokens if token}
    out = []
    for row in rows:
        asset = _text_value(_g(row, 'asset_id', 'token_id', default=None))
        if not asset:
            raise ValueError('position has no asset id for scoped inventory')
        if asset in wanted:
            out.append(row)
    return out


def _g(row, *names, default=None):
    """Field access that works for both SDK models and plain dicts."""
    for n in names:
        if isinstance(row, dict):
            if n in row:
                return row[n]
        elif hasattr(row, n):
            return getattr(row, n)
    return default


def _num(value, default=0.0):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def cancel_result(res, expected=None):
    """(n_canceled, failures) from a CancelOrdersResponse / dict / None.

    The CLOB reports per-order cancel failures in `not_canceled` instead of
    raising -- ignoring that field would make a *failed* protective cancel look
    successful (§36 would be silently unprotected).
    """
    if res is None:
        # A protective cancel with no response is UNKNOWN, never success.
        return 0, {'*': 'no cancel response'}
    if isinstance(res, dict):
        # An empty dict is a valid "nothing to cancel" response.  A non-empty
        # dict must carry one of the documented fields; otherwise we cannot
        # claim the cancel was confirmed.
        recognized = (not res) or any(
            k in res for k in ('canceled', 'not_canceled', 'notCanceled'))
    else:
        recognized = any(hasattr(res, k) for k in
                         ('canceled', 'not_canceled', 'notCanceled'))
    if not recognized:
        return 0, {'*': f'unrecognized cancel response {type(res).__name__}'}
    canceled = _g(res, 'canceled', default=()) or ()
    not_canceled = _g(res, 'not_canceled', 'notCanceled', default={}) or {}
    if isinstance(canceled, str):
        return 0, {'*': 'malformed canceled field'}
    try:
        n = len(canceled)
    except TypeError:
        n = 0
    if not_canceled and not hasattr(not_canceled, 'items'):
        return n, {'*': f'malformed not_canceled {type(not_canceled).__name__}'}
    fails = dict(not_canceled) if hasattr(not_canceled, 'items') else {}
    if expected is not None:
        try:
            canceled_ids = {str(x) for x in canceled}
        except TypeError:
            canceled_ids = set()
        missing = {str(x) for x in expected} - canceled_ids
        for oid in sorted(missing):
            fails.setdefault(oid, 'not confirmed canceled')
    return n, fails


def inventory_from_positions(rows, tokens=None):
    """Position rows -> {cond: dict(yes,no,yes_cost,no_cost)} for quote_engine.

    Accepts SDK Position models or plain dicts (condition_id/conditionId,
    current_size/size, avg_price/avgPrice).  A positive-size row whose cost or
    identity is missing raises instead of being silently treated as zero
    exposure.
    """
    inv = {}
    wanted = None if tokens is None else {str(token) for token in tokens if token}
    for r in rows:
        cond = _g(r, 'condition_id', 'conditionId')
        oc = str(_g(r, 'outcome', default='') or '').lower()
        asset = _text_value(_g(r, 'asset_id', 'token_id', default=None))
        if wanted is not None:
            if not asset:
                raise ValueError('position has no asset id for scoped inventory')
            if asset not in wanted:
                continue
        try:
            sz = float(_g(r, 'current_size', 'size', default=None))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError('position has an invalid size') from exc
        if not math.isfinite(sz) or sz < 0:
            raise ValueError('position has an invalid size')
        if sz <= 0:
            continue
        try:
            avg = float(_g(r, 'avg_price', 'avgPrice', default=None))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError('position has an invalid cost') from exc
        if not math.isfinite(avg) or avg < 0:
            raise ValueError('position has an invalid cost')
        if not cond or oc not in ('yes', 'no'):
            raise ValueError('position has no usable condition/outcome')
        p = inv.setdefault(cond, dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
        p[oc] += sz
        p[oc + '_cost'] += sz * avg
    return inv


def _fill_leg_avg(fill, positions=None):
    """Conservative average of the leg after a BUY fill.

    The live protective-cancel decision must use the same pair-cost invariant as
    ``shadow.process_prints``: a resting opposite quote may remain only while
    ``filled_leg_avg + opposite_price <= 1 - min_edge``.  If the prior wallet
    snapshot or its cost basis is unknown, return ``None`` so the caller cancels
    the opposite leg unconditionally rather than inferring safety from the fill
    price alone.
    """
    cond = str(_g(fill, 'condition_id', 'conditionId', 'market',
                  default='') or '').lower()
    outcome = str(_g(fill, 'outcome', default='') or '').lower()
    price = _num(_g(fill, 'price', default=None), None)
    size = _num(_g(fill, 'size', default=None), None)
    if not cond or outcome not in ('yes', 'no') or price is None or size is None:
        return None
    if not math.isfinite(price) or not math.isfinite(size):
        return None
    if price < 0.0 or price > 1.0 or size <= 0.0:
        return None
    pos = (positions or {}).get(cond) or {}
    held = _num(pos.get(outcome), 0.0)
    cost = _num(pos.get(outcome + '_cost'), 0.0)
    if held <= 1e-9 or cost <= 0.0:
        return None
    return max(price, cost / held)


def _apply_fill_to_inventory(positions, fill):
    """Apply one BUY fill to a local decision inventory (no wallet mutation)."""
    cond = str(_g(fill, 'condition_id', 'conditionId', 'market',
                  default='') or '').lower()
    outcome = str(_g(fill, 'outcome', default='') or '').lower()
    price = _num(_g(fill, 'price', default=None), None)
    size = _num(_g(fill, 'size', default=None), None)
    if (not cond or outcome not in ('yes', 'no') or price is None
            or size is None or price < 0.0 or price > 1.0 or size <= 0.0):
        return False
    pos = positions.setdefault(cond, dict(
        yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
    pos[outcome] += size
    pos[outcome + '_cost'] += size * price
    return True


def managed_tokens_from_state(state, positions=None, tok=None, ledger=None):
    """Tokens this desk actually owns or has tried to quote.

    Do not seed this from the whole universe: a shared wallet may contain
    manual orders/positions in an unrelated weather market.  Scope is built
    only from this desk's persisted quote set and immutable ledger evidence.
    """
    managed = {str(x) for x in (state.get('quoted_tokens') or []) if x}
    managed.update(_active_ambiguous_guards(state))
    for key, value in (state.get('tok_pairs') or {}).items():
        if key:
            managed.add(str(key))
        if value:
            managed.add(str(value))
    for row in positions or ():
        token = _text_value(_g(row, 'asset_id', 'token_id', default=None))
        if token:
            managed.add(token)
    if ledger is not None:
        for kind in ('order_intent', 'order_accepted', 'fill_confirmed'):
            for event in ledger.events(kind):
                asset = ((event.get('data') or {}).get('asset_id'))
                if asset:
                    managed.add(str(asset))
        try:
            import live_ledger
            managed.update(live_ledger.open_order_ambiguities(ledger))
            for signal in live_ledger.open_fill_signal_guards(ledger):
                asset = str(signal.get('asset_id') or '')
                if asset:
                    managed.add(asset)
        except Exception as exc:
            print('managed token guard read failed:',
                  type(exc).__name__, str(exc)[:120])
    # Expand only from a token we already own/quote to its binary opposite.
    # Never seed from the whole universe: this desk may share a wallet with
    # unrelated manual weather positions.
    for cond, pair in (tok or {}).items():
        if cond == '_end' or not pair:
            continue
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            continue
        try:
            yes, no = str(pair[0]), str(pair[1])
        except (TypeError, IndexError):
            continue
        if yes in managed or no in managed:
            managed.update((yes, no))
    return managed


def _ledger_owned_orders(ledger):
    """Return active order id -> identity for orders this desk submitted.

    ``None`` means no ledger evidence is available (legacy/test callers).  A
    populated ledger with no active accepted orders returns an empty map, which
    lets live cancellation distinguish this desk's orders from manual orders in
    a shared wallet instead of treating every order on a token as ours.
    """
    if ledger is None or not hasattr(ledger, 'events'):
        return None
    import live_ledger
    events = ledger.events()
    lifecycle_kinds = {
        'order_intent', 'order_accepted', 'order_rejected',
        'order_inflight_resolved', 'order_terminal',
        'cancel_requested', 'cancel_result', 'ambiguous_order_guard',
        'ambiguous_order_cleared'}
    if not any(event.get('kind') in lifecycle_kinds for event in events):
        # An empty/read-only ledger cannot distinguish a manual order from an
        # invisible strategy order.  Retain legacy fail-closed behavior until
        # this ledger has recorded at least one order lifecycle event.
        return None
    owned = {}
    state = live_ledger.unresolved_order_state(ledger)
    if state.get('inflight'):
        raise RuntimeError('an order submission is still in-flight')
    for row in state.get('accepted') or ():
        order_id = str(row.get('order_id') or '')
        if not order_id:
            continue
        owned[order_id] = dict(
            asset_id=str(row.get('asset_id') or ''),
            condition_id=str(row.get('condition_id') or ''))
    for token, order_ids in live_ledger.open_order_ambiguities(ledger).items():
        for order_id in order_ids or ():
            order_id = str(order_id or '')
            if order_id:
                owned.setdefault(order_id, dict(
                    asset_id=str(token or ''), condition_id=''))
    return owned


def unmanaged_wallet_assets(snapshot, managed_tokens):
    """Find OPEN wallet positions/orders outside this desk's managed scope.

    The live budget and protective-cancel logic can only be correct for tokens
    this process knows about.  An unrelated manual position in a shared wallet
    would otherwise be invisible to inventory and could let total risk exceed
    the configured cap.  Fail closed on any such asset.
    """
    managed = {str(token) for token in (managed_tokens or ()) if token}
    positions, orders = [], []
    for row in (snapshot or {}).get('positions') or ():
        asset = _text_value(_g(row, 'asset_id', 'token_id', default=None))
        try:
            size = float(_g(row, 'current_size', 'size', default=0.0))
        except (TypeError, ValueError, OverflowError):
            size = None
        if size is None or not math.isfinite(size):
            positions.append(dict(
                asset_id=asset or None,
                condition_id=_text_value(_g(row, 'condition_id',
                                            'conditionId', default=None)) or None,
                outcome=_text_value(_g(row, 'outcome', default=None)) or None,
                size=None))
            continue
        if size <= 1e-9 or asset in managed:
            continue
        positions.append(dict(
            asset_id=asset or None,
            condition_id=_text_value(_g(row, 'condition_id', 'conditionId',
                                        default=None)) or None,
            outcome=_text_value(_g(row, 'outcome', default=None)) or None,
            size=size))
    for row in (snapshot or {}).get('open_orders') or ():
        asset = _text_value(_g(row, 'asset_id', 'token_id', default=None))
        if asset in managed:
            continue
        orders.append(dict(
            asset_id=asset or None,
            condition_id=_text_value(_g(row, 'condition_id', 'conditionId',
                                        default=None)) or None,
            order_id=_text_value(_g(row, 'id', 'order_id', default=None)) or None))
    return dict(positions=positions, orders=orders)


def collect_account_snapshot(client, ledger=None, cycle=None, phase='start',
                             record=True):
    """Read-only wallet snapshot used for restart/audit reconciliation."""
    user = _funder(client)
    positions = fetch_positions(client, user=user)
    validate_position_rows(positions)
    try:
        open_orders = sdk_items_complete(client.list_open_orders())
    except Exception:
        open_orders = []
        raise
    balance, collateral_usd = fetch_collateral(client)
    if ledger is not None and record:
        ledger.record_position_snapshot(positions, cycle=cycle, phase=phase,
                                        balance=balance,
                                        collateral_usd=collateral_usd,
                                        open_orders=open_orders)
    return dict(user=user, positions=positions, open_orders=open_orders,
                balance=balance, collateral_usd=collateral_usd)


def fetch_collateral(client):
    """Return ``(raw_base_units, pUSD)``; both are None on an unknown balance.

    The live cash guard must fail closed.  A transient balance endpoint error is
    not zero collateral: returning None blocks new placement without cancelling
    existing orders, while a real zero is allowed to trim the target set.
    """
    try:
        balance = _g(client.get_balance_allowance(asset_type='COLLATERAL'),
                     'balance', default=None)
        if balance is None:
            return None, None
        collateral_usd = float(balance) / 1_000_000.0
        if not math.isfinite(collateral_usd) or collateral_usd < 0:
            return None, None
        return balance, collateral_usd
    except Exception:
        return None, None


def _position_size_map(rows):
    """Aggregate wallet position rows by asset id."""
    out = {}
    for row in rows or ():
        asset = _text_value(_g(row, 'asset_id', 'token_id', default=None))
        if not asset:
            continue
        size = _num(_g(row, 'current_size', 'size', default=0.0))
        out[asset] = out.get(asset, 0.0) + size
    return out


def validate_position_rows(rows, tokens=None):
    """Reject a position row that cannot be safely included in inventory.

    A malformed row with positive size is not equivalent to no position.  The
    old parser skipped it, which made a partial API response look like reduced
    exposure.  Keep zero-size historical rows harmless, but fail closed for any
    held row that cannot be attributed or costed.
    """
    wanted = None if tokens is None else {str(token) for token in tokens if token}
    for row in rows or ():
        asset = _text_value(_g(row, 'asset_id', 'token_id', default=None))
        if wanted is not None:
            if not asset:
                raise ValueError('position has no asset id for scoped inventory')
            if asset not in wanted:
                continue
        try:
            size = float(_g(row, 'current_size', 'size', default=None))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError('position has an invalid size') from exc
        if not math.isfinite(size) or size < 0:
            raise ValueError('position has an invalid size')
        if size <= 1e-9:
            continue
        cond = _g(row, 'condition_id', 'conditionId', default=None)
        outcome = str(_g(row, 'outcome', default='') or '').lower()
        try:
            avg = float(_g(row, 'avg_price', 'avgPrice', default=None))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError('position has an invalid cost') from exc
        if not cond or outcome not in ('yes', 'no'):
            raise ValueError('position has no usable condition/outcome')
        if not math.isfinite(avg) or avg < 0:
            raise ValueError('position has an invalid cost')
    return True


def position_snapshot_guard(prior_snapshot, rows, tokens=None, ledger=None):
    """Return a guard reason when a snapshot loses prior scoped inventory.

    An empty or partial listing is not proof that a position disappeared.  Only
    callers that have an explicit terminal event may record a new zero snapshot;
    the normal cycle path keeps the previous snapshot as its baseline and blocks
    placement instead.
    """
    validate_position_rows(rows, tokens=tokens)
    if not prior_snapshot:
        return None
    prior_rows = (prior_snapshot.get('data') or {}).get('positions') or ()
    wanted = None if tokens is None else {str(token) for token in tokens if token}
    prior = _position_size_map(prior_rows)
    current = _position_size_map(rows)
    meta = {}
    for row in prior_rows:
        asset = _text_value(_g(row, 'asset_id', 'token_id', default=None))
        if asset:
            meta[asset] = row
    terminal_conditions, terminal_assets = set(), set()
    fill_delta = {}
    if ledger is not None:
        try:
            events = ledger.events()
        except Exception as exc:
            return dict(reason='position history could not be read',
                        error=f'{type(exc).__name__}: {exc}')
        snapshot_id = prior_snapshot.get('event_id')
        snapshot_idx = next(
            (i for i, event in enumerate(events)
             if event.get('event_id') == snapshot_id), None)
        if snapshot_idx is not None:
            for event in events[snapshot_idx + 1:]:
                if event.get('kind') == 'fill_confirmed':
                    data = event.get('data') or {}
                    asset = _text_value(
                        _g(data, 'asset_id', 'asset', default=''))
                    side = _text_value(data.get('side')).upper()
                    size = _num(data.get('size'))
                    if asset and side in ('BUY', 'SELL') and size > 0:
                        fill_delta[asset] = fill_delta.get(asset, 0.0) + (
                            size if side == 'BUY' else -size)
                    continue
                if event.get('kind') not in (
                        'merge_confirmed', 'redeem_confirmed', 'sell_realized'):
                    continue
                data = event.get('data') or {}
                cond = _text_value(data.get('condition_id')).lower()
                asset = _text_value(data.get('asset_id'))
                if cond:
                    terminal_conditions.add(cond)
                if asset:
                    terminal_assets.add(asset)
    decreased = []
    for asset, size in prior.items():
        if size <= 1e-9 or (wanted is not None and asset not in wanted):
            continue
        now = current.get(asset, 0.0)
        expected = size + fill_delta.get(asset, 0.0)
        if now >= expected - 1e-6:
            continue
        row = meta.get(asset) or {}
        cond = _text_value(row.get('condition_id')).lower()
        explained = (asset in terminal_assets
                     or (cond and cond in terminal_conditions))
        if not explained:
            decreased.append(dict(asset_id=asset, prior=size, current=now))
    if decreased:
        return dict(reason='prior position disappeared or shrank without a '
                           'terminal ledger event',
                    changed_assets=decreased)
    return None


def fills_reflected_in_positions(ledger, fills, positions, snapshot=None,
                                 tol=1e-6):
    """Prove that confirmed fills are visible in the current wallet view.

    The paper desk applies a fill to inventory immediately.  The data API can
    lag the CLOB confirmation, so placing the next quote from a stale position
    snapshot can recreate the opposite leg that was just protectively
    cancelled.  Use the last position snapshot *before* the fill-detection pass
    as the baseline, add every ledger fill after it, and compare that expected
    position with the current wallet rows.

    A buy is reflected when the wallet has at least the expected shares; a sell
    when it has at most the expected shares.  A net-zero or ambiguous change
    requires an exact match.  Missing history is a failure, never a pass.
    """
    fills = list(fills or ())
    if not fills:
        return True, []
    if ledger is None:
        return False, [dict(reason='no ledger')]
    events = ledger.events()
    if snapshot is None:
        snapshot = ledger.latest('position_snapshot')
    if not isinstance(snapshot, dict) or not snapshot:
        return False, [dict(reason='no prior position snapshot')]
    snap_id = snapshot.get('event_id')
    snap_idx = next((i for i, event in enumerate(events)
                     if event.get('event_id') == snap_id), None)
    if snap_idx is None:
        return False, [dict(reason='prior position snapshot is not in ledger')]

    base = _position_size_map(
        (snapshot.get('data') or {}).get('positions') or ())
    expected = dict(base)
    seen = set()

    def apply(data):
        asset = _text_value(data.get('asset_id'))
        side = _text_value(data.get('side')).upper()
        size = _num(data.get('size'))
        if not asset or size <= 0 or side not in ('BUY', 'SELL'):
            return False
        delta = size if side == 'BUY' else -size
        expected[asset] = expected.get(asset, 0.0) + delta
        return True

    for event in events[snap_idx + 1:]:
        if event.get('kind') != 'fill_confirmed':
            continue
        data = event.get('data') or {}
        key = tuple(data.get('trade_key') or ())
        if key:
            seen.add(key)
        if not apply(data):
            return False, [dict(reason='ledger fill has invalid side/size')]
    for fill in fills:
        key = tuple(_trade_key(fill))
        if key in seen:
            continue
        if not apply(dict(asset_id=_g(fill, 'asset_id', 'asset', 'token_id',
                                      default=None),
                          side=_g(fill, 'side', default=None),
                          size=_g(fill, 'size', default=None))):
            return False, [dict(reason='confirmed fill has invalid side/size')]

    current = _position_size_map(positions)
    check_assets = {asset for asset in set(base) | set(expected)
                    if abs(expected.get(asset, 0.0) - base.get(asset, 0.0)) > tol}
    for fill in fills:
        asset = _text_value(_g(fill, 'asset_id', 'asset', 'token_id',
                               default=None))
        if asset:
            check_assets.add(asset)
    mismatches = []
    for asset in sorted(check_assets):
        before = base.get(asset, 0.0)
        want = expected.get(asset, 0.0)
        have = current.get(asset, 0.0)
        delta = want - before
        if delta > tol:
            reflected = have >= want - tol
        elif delta < -tol:
            reflected = have <= want + tol
        else:
            reflected = abs(have - want) <= tol
        if not reflected:
            mismatches.append(dict(asset_id=asset, baseline=before,
                                   expected=want, wallet=have,
                                   delta=delta))
    return not mismatches, mismatches


def baseline_trade_cursor(client, ledger, state):
    """Pin a first-run baseline so historical wallet trades are not booked."""
    if (float(state.get('last_trade_ts') or 0) > 0
            or ledger.events('fill_confirmed')
            or ledger.latest('trade_baseline')):
        return ledger.recover_state(state)
    try:
        trades = _list_account_trades(client)
    except Exception as exc:
        raise RuntimeError(
            'cannot establish account-trade baseline; refusing to guess '
            'which historical fills belong to this run') from exc
    timed = []
    for trade in trades:
        try:
            live_ledger.validate_trade_row(trade)
        except (TypeError, ValueError) as exc:
            raise ValueError(f'account-trade row validation failed: {exc}') from exc
        ts = _ts(_g(trade, 'matched_at', 'match_time', 'created_at'))
        if ts <= 0:
            raise ValueError('account trade has no usable timestamp')
        status = _trade_status(trade)
        if status is None:
            raise ValueError('account trade has no status')
        if (status not in (_FILL_CONFIRMED, _FILL_FAILED)
                and status not in _FILL_PENDING):
            raise ValueError(f'unknown account trade status {status!r}')
        timed.append((ts, trade, status))
    pending_ts = [ts for ts, _trade, status in timed
                  if status in _FILL_PENDING]
    # A first-run baseline must not jump past an older MATCHED/MINED trade.
    # That trade can still become CONFIRMED later; if the cursor is already at
    # a newer timestamp, the fill would never be booked or protected.  Start at
    # the oldest non-terminal trade and explicitly mark only terminal history
    # at/after that boundary as already seen.
    baseline_ts = min(pending_ts) if pending_ts else max(
        (ts for ts, _t, _status in timed), default=0.0)
    seen_keys = [_trade_key(t) for ts, t, status in timed
                 if ts >= baseline_ts and status not in _FILL_PENDING]
    boundary_keys = [_trade_key(t) for ts, t, status in timed
                     if ts == baseline_ts and status not in _FILL_PENDING]
    state['last_trade_ts'] = baseline_ts
    state['seen_trade_keys'] = _bounded_keys(seen_keys)
    ledger.append('trade_baseline',
                  dict(account_trades=len(trades),
                       latest_matched_at=baseline_ts,
                       boundary_keys=[list(k) for k in boundary_keys],
                       seen_keys=[list(k) for k in seen_keys],
                       pending_at_baseline=len(pending_ts)),
                  key=('trade_baseline', len(trades), baseline_ts))
    return ledger.recover_state(state)


def audit_live_account(client, ledger, state, cycle=None, start_ts=None,
                       recover_pending=False, record_result=True):
    """Read wallet state and compare it with the append-only ledger."""
    import live_ledger
    snapshot = collect_account_snapshot(client, ledger=None, cycle=cycle)
    user = snapshot['user']
    positions = snapshot['positions']
    open_orders = snapshot['open_orders']
    try:
        if start_ts is None:
            start_ts = ledger.first_ts()
        if start_ts is None:
            # An empty ledger has no live history to audit.  Do not treat the
            # wallet's entire historical trade feed as missing ledger events.
            start_ts = time.time()
        after = max(0, int(float(start_ts)) - 1) if start_ts else None
        trades = _list_account_trades(client, after=after)
    except Exception as exc:
        raise RuntimeError('audit cannot list account trades') from exc
    try:
        kwargs = dict(user=user, activity_types=('TRADE', 'MERGE', 'REDEEM'),
                      page_size=100)
        if start_ts is not None and float(start_ts) > 0:
            kwargs['start'] = int(float(start_ts))
        activities = sdk_items_complete(client.list_activity(**kwargs))
    except Exception as exc:
        raise RuntimeError('audit cannot list account activity') from exc
    if record_result:
        ledger.record_activity_snapshot(
            activities, cycle=cycle, phase='audit', account=user)
    result = live_ledger.audit_live(
        ledger, positions=positions, trades=trades,
        open_orders=open_orders, activities=activities,
        managed_tokens=managed_tokens_from_state(state, ledger=ledger),
        start_ts=start_ts, recover_pending=recover_pending, strict=True)
    if record_result:
        ledger.append('audit_result', result, cycle=cycle)
    return result


def reconcile_pending_transactions(client, ledger, cycle=None, user=None):
    """Try to confirm pending merge/redeem txs from wallet activity.

    The live loop calls this before placing.  If activity is unavailable or the
    tx is still absent, the caller must keep placement blocked.
    """
    import live_ledger
    user = user or _funder(client)
    pending = live_ledger.pending_transactions(ledger)
    if not pending:
        return dict(reconciled=[], remaining=[])
    recorded = [float(item.get('recorded_at') or 0.0) for item in pending
                if item.get('recorded_at')]
    kwargs = dict(user=user, activity_types=('MERGE', 'REDEEM'), page_size=100)
    if recorded:
        kwargs['start'] = max(0, int(min(recorded)) - 120)
    try:
        activities = sdk_items_complete(client.list_activity(**kwargs))
    except Exception as exc:
        return dict(reconciled=[], remaining=pending,
                    error=f'{type(exc).__name__}: {exc}')
    return live_ledger.reconcile_pending_transactions(
        ledger, activities, cycle=cycle)


# ---------------------------------------------------------------- quotes
def load_ctx():
    import shadow
    books_new, _ = shadow.tail_jsonl('data/tape/books.jsonl', 0)
    empty_path = getattr(shadow, 'EMPTY_BOOKS_FILE', '')
    empty_rows, _ = (shadow.tail_jsonl(empty_path, 0)
                     if empty_path and os.path.exists(empty_path) else ([], 0))
    books = shadow.latest_books(books_new + empty_rows, {'_books_last': {}},
                                CFG.get('book_keep', 300))
    uni, tok, vol, tick = shadow.load_universe()
    if HIGHEST_ONLY:
        tok, vol, tick = shadow.highest_only_filter(uni, tok, vol, tick)
    pys, _ = shadow.load_pyes()
    return books, tok, vol, tick, pys


def asset_map(tok):
    m = {}
    for cond, t in tok.items():
        if cond == '_end' or not t:
            continue
        m[str(t[0])] = (cond, 'yes')
        m[str(t[1])] = (cond, 'no')
    return m


def target_quotes(inv_positions, ctx=None, st=None):
    import shadow
    books, tok, vol, tick, pys = ctx or load_ctx()
    state = st if st is not None else {}
    state['positions'] = inv_positions
    if st is not None:
        shadow.update_mid_hist(st, books)
    return shadow.make_quotes(books, tok, vol, pys, state, tick), tok


def snap_price(px, tick):
    """Floor a BUY price onto the market's tick grid (never overpay).

    Book snapshots occasionally carry a bid that is off the market tick (e.g.
    yes_bid=0.016 on a 0.01-tick market); the quote engine then emits an
    off-grid price the exchange rejects.  Flooring keeps the order valid and
    can only lower what we pay.
    """
    t = float(tick or 0)
    if t <= 0:
        return round(float(px), 6)
    n = int(float(px) / t + 1e-9)
    return round(n * t, 6)


def intents_from(quotes, tick=None, ladder=0, budget=None):
    """Expand quote-engine output into live order intents.

    Base quotes are kept first so ladder extras can never crowd out the
    quotes that the quote engine selected.  If a budget is supplied, it caps
    total resting notional, including every ladder level.
    """
    import shadow
    tick = tick or {}
    base, extras = [], []
    for score, cond, yo, no in quotes:
        t = tick.get(cond) or CFG['tick']
        for leg, o in (('yes', yo), ('no', no)):
            if not o:
                continue
            try:
                raw_px = float(o['price'])
                raw_sz = float(o['size'])
                px = snap_price(raw_px, t)
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f'invalid quote intent: {o!r}') from exc
            if (not math.isfinite(px) or px <= 0 or px >= 1
                    or not math.isfinite(raw_sz) or raw_sz <= 0):
                continue
            levels = shadow.price_ladder(px, t, max(0, int(ladder)),
                                         min_price=CFG.get('min_leg_price'))
            for i, level in enumerate(levels):
                row = dict(cond=cond, leg=leg, token=o['token'],
                           price=level, size=raw_sz, tick=t)
                (base if i == 0 else extras).append(row)
    out = base + extras
    if budget is None:
        return out
    kept, used = [], 0.0
    for row in out:
        cost = row['price'] * row['size']
        if used + cost > float(budget) + 1e-9:
            continue
        kept.append(row)
        used += cost
    return kept


# ---------------------------------------------------------------- live bits
_AMBIGUOUS_UNKNOWN_ORDER_ID = ''


def _live_scalar(value):
    return isinstance(value, (str, int, float)) and not isinstance(value, bool)


def _clean_mid_hist(hist):
    """Validate and compact the 3h NO-mid history stored in live state."""
    if not isinstance(hist, dict):
        raise ValueError('state._mid_hist is not an object')
    out = {}
    for cond, points in hist.items():
        if not isinstance(cond, str) or not isinstance(points, (list, tuple)):
            raise ValueError('state._mid_hist has an invalid entry')
        clean = []
        for point in points[-24:]:
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                raise ValueError('state._mid_hist point is invalid')
            ts, mid = point
            if (not isinstance(ts, (int, float)) or isinstance(ts, bool)
                    or not math.isfinite(float(ts)) or float(ts) < 0
                    or not isinstance(mid, (int, float)) or isinstance(mid, bool)
                    or not math.isfinite(float(mid)) or not 0.0 <= float(mid) <= 1.0):
                raise ValueError('state._mid_hist point is invalid')
            clean.append([int(ts), float(mid)])
        if clean:
            out[cond] = clean
    return out


def _validate_live_state(st):
    """Reject a parseable-but-structurally-invalid live state.

    These fields are dereferenced on every cycle.  In particular a wrong
    ``positions``/``tok_pairs`` shape can make the desk believe it has no
    inventory or lose the token->opposite map used for protective cancels.
    Missing optional fields are allowed for legacy state files, but a present
    field must have the exact shape the live loop expects.
    """
    if not isinstance(st, dict):
        raise ValueError('state is not an object')

    for key in ('last_trade_ts', '_pending_ts', 'book_off'):
        if key not in st:
            continue
        value = st[key]
        if (not isinstance(value, (int, float)) or isinstance(value, bool)
                or not math.isfinite(float(value)) or float(value) < 0):
            raise ValueError(f'state.{key} is invalid')

    if '_pending_recovery_cooldown' in st:
        value = st['_pending_recovery_cooldown']
        if (not isinstance(value, int) or isinstance(value, bool)
                or value < 0):
            raise ValueError('state._pending_recovery_cooldown is invalid')

    if '_merge_reflection_pending' in st:
        value = st['_merge_reflection_pending']
        if (not isinstance(value, list)
                or any(not isinstance(cond, str) or not cond for cond in value)):
            raise ValueError('state._merge_reflection_pending is invalid')

    if 'cycle' in st:
        value = st['cycle']
        if (not isinstance(value, int) or isinstance(value, bool)
                or value < 0):
            raise ValueError('state.cycle is invalid')

    for key in ('seen_trade_keys', '_pending_trade_keys'):
        if key not in st:
            continue
        value = st[key]
        if not isinstance(value, list):
            raise ValueError(f'state.{key} is not a list')
        for item in value:
            if (not isinstance(item, (list, tuple)) or len(item) < 2
                    or not all(_live_scalar(part) for part in item)):
                raise ValueError(f'state.{key} has an invalid key')

    if 'quoted_tokens' in st:
        value = st['quoted_tokens']
        if not isinstance(value, list) or not all(_live_scalar(v) for v in value):
            raise ValueError('state.quoted_tokens is invalid')

    if '_ambiguous_order_guards' in st:
        guards = st['_ambiguous_order_guards']
        if not isinstance(guards, dict):
            raise ValueError('state._ambiguous_order_guards is not an object')
        for token, order_ids in guards.items():
            if not isinstance(token, str) or not token:
                raise ValueError(
                    'state._ambiguous_order_guards has an invalid token')
            if not isinstance(order_ids, list):
                raise ValueError(
                    'state._ambiguous_order_guards has invalid order ids')
            if any(not isinstance(order_id, str) for order_id in order_ids):
                raise ValueError(
                    'state._ambiguous_order_guards has invalid order ids')

    if '_mid_hist' in st:
        _clean_mid_hist(st['_mid_hist'])

    for key in ('tok_pairs', '_books_last', '_end'):
        if key not in st:
            continue
        value = st[key]
        if not isinstance(value, dict):
            raise ValueError(f'state.{key} is not an object')
    for key, value in (st.get('tok_pairs') or {}).items():
        if not _live_scalar(key) or not _live_scalar(value):
            raise ValueError('state.tok_pairs has an invalid mapping')

    if 'quote_meta' in st:
        meta = st['quote_meta']
        if not isinstance(meta, dict):
            raise ValueError('state.quote_meta is not an object')
        for key, value in meta.items():
            if not isinstance(key, str) or not isinstance(value, dict):
                raise ValueError('state.quote_meta has an invalid entry')
            size = value.get('size')
            if (not isinstance(size, (int, float)) or isinstance(size, bool)
                    or not math.isfinite(float(size)) or float(size) < 0):
                raise ValueError('state.quote_meta.size is invalid')
            sleeves = value.get('sleeve_sizes', {})
            if not isinstance(sleeves, dict):
                raise ValueError('state.quote_meta.sleeve_sizes is invalid')
            for sleeve, amount in sleeves.items():
                if (not _live_scalar(sleeve)
                        or not isinstance(amount, (int, float))
                        or isinstance(amount, bool)
                        or not math.isfinite(float(amount))
                        or float(amount) < 0):
                    raise ValueError('state.quote_meta.sleeve_sizes is invalid')


def load_state(strict=False):
    if os.path.exists(STATE_PATH):
        try:
            st = pmlib.load_json_strict(STATE_PATH)
            _validate_live_state(st)
            st.setdefault('last_trade_ts', 0)
            return st
        except Exception as e:
            if strict:
                print(f"REFUSED: live state is unreadable or structurally "
                      f"invalid ({type(e).__name__}: {str(e)[:120]}); "
                      "preserving it for recovery")
                raise SystemExit(2)
            # Never start silently "fresh": the persisted token/opposite map is
            # what keeps stale orders cancellable.  Keep the evidence, say it.
            bad = "%s.corrupt-%d" % (STATE_PATH, int(time.time()))
            try:
                os.replace(STATE_PATH, bad)
            except Exception:
                bad = STATE_PATH
            print(f"WARN: live state unreadable ({type(e).__name__}: {str(e)[:80]})"
                  f" -> moved to {bad}; starting with an empty state")
    return dict(last_trade_ts=0)


def save_state(st):
    d = os.path.dirname(STATE_PATH)
    if d:
        os.makedirs(d, exist_ok=True)
    # Persist the 3h NO-mid history so a live restart has the same stable-3h
    # input as paper.  update_mid_hist bounds each condition to 24 points.
    payload = dict(st)
    if '_mid_hist' in payload:
        payload['_mid_hist'] = _clean_mid_hist(payload['_mid_hist'])
    pmlib.atomic_write_json(STATE_PATH, payload)


def _ts(x):
    """Best-effort epoch seconds from an SDK timestamp (int/str/datetime)."""
    if x is None:
        return 0
    if isinstance(x, (int, float)):
        return int(x)
    try:
        import datetime as _dt
        if isinstance(x, _dt.datetime):
            if x.tzinfo is None:
                x = x.replace(tzinfo=_dt.timezone.utc)
            return int(x.timestamp())
        s = str(x).replace('Z', '+00:00')
        parsed = _dt.datetime.fromisoformat(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=_dt.timezone.utc)
        return int(parsed.timestamp())
    except Exception:
        return 0


def _trade_key(t):
    """Stable identity for an account trade across cycles/restarts.

    The SDK exposes a trade id for ClobTrade.  Fall back to the economic fields
    when an older client does not, so a same-second boundary fill is still
    distinguishable from one already processed.
    """
    ident = _g(t, 'id', 'trade_id', default=None)
    if ident is not None and str(ident):
        return ('id', str(ident))
    return ('row', _ts(_g(t, 'matched_at', 'match_time', 'created_at',
                          'timestamp')),
            str(_g(t, 'asset_id', 'asset', default='') or ''),
            str(_g(t, 'side', default='') or ''),
            str(_g(t, 'price', default='') or ''),
            str(_g(t, 'size', default='') or ''),
            str(_g(t, 'transaction_hash', 'tx_hash', default='') or ''))


def _bounded_keys(keys, limit=5000):
    """JSON-friendly, bounded dedup key list (last occurrence wins)."""
    return [list(k) for k in list(dict.fromkeys(keys))[-limit:]]


_FILL_CONFIRMED = 'CONFIRMED'
_FILL_FAILED = 'FAILED'
_FILL_PENDING = frozenset({
    'MATCHED', 'MATCHED_NOT_BROADCASTED', 'MINED', 'RETRYING',
})


def _trade_status(t):
    """Normalized trade status, or None for legacy rows without a status."""
    raw = _g(t, 'status', default=None)
    if raw is None:
        return None
    if hasattr(raw, 'value'):
        raw = raw.value
    status = str(raw).strip().upper()
    if not status:
        return None
    prefix = 'TRADE_STATUS_'
    return status[len(prefix):] if status.startswith(prefix) else status


def detect_new_fills(client, st, advance=True, return_pending=False,
                     return_failed=False, managed_tokens=None):
    """New, on-chain-confirmed maker fills since the last cycle.

    The CLOB account-trades feed is not a final-fill feed: ``MATCHED``,
    ``MATCHED_NOT_BROADCASTED``, ``MINED`` and ``RETRYING`` are still
    non-terminal, and only ``CONFIRMED`` may be booked as a fill.  Treating a
    matched-but-not-broadcasted row as final can cancel the opposite quote and
    leave the desk with a ghost position if settlement later reverts.

    A non-terminal row holds the timestamp cursor back, even when a newer row
    is already confirmed, so an older trade that confirms out of order is not
    lost.  ``FAILED`` is terminal and is skipped without being booked.
    A row without ``status`` fails closed; only an explicit terminal status may
    advance the cursor or book a fill.

    With ``return_pending=True`` the result is ``(fills, pending)``.  Callers
    should cancel the opposite quote for both lists immediately, but only the
    confirmed list may be booked.  Cancelling on a pending trade is safe: if
    that match later reverts, the next cycle can re-quote.

    `advance=False` leaves the cursor untouched so the caller can move it only
    AFTER every protective cancel succeeded -- advancing first would silently
    drop the §36 cancel if the process died mid-cycle.
    """
    try:
        since = float(st.get('last_trade_ts', 0) or 0.0)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('fill cursor is not a valid timestamp') from exc
    if not math.isfinite(since) or since < 0:
        raise ValueError('fill cursor is not a valid timestamp')
    if since > time.time() + 300:
        # A clock rollback or corrupt state would otherwise query with a future
        # ``after`` filter forever and silently skip every real fill.  Re-scan;
        # the durable trade keys/ledger still deduplicate already booked rows.
        print('  fill cursor is in the future; rebuilding from full trade history')
        since = 0.0
    out, newest = [], since
    pending_ts = []
    pending = []
    failed = []
    seen = {tuple(k) if isinstance(k, list) else k
            for k in (st.get('seen_trade_keys') or [])}
    wallet = _funder(client)
    scope = (None if managed_tokens is None
             else {str(token) for token in managed_tokens if token})
    pending_keys = []
    try:
        # SDK returns a Paginator whose __iter__ yields Page objects -- unwrap
        # to items, else NO fill is ever seen and §36 (cancel the opposite leg)
        # silently never fires.
        after = max(0, int(float(since)) - 1) if float(since) > 0 else None
        trades = _list_account_trades(client, after=after)
    except Exception as e:
        print("  list_account_trades error:", type(e).__name__, str(e)[:120])
        # Returning [] here is indistinguishable from "no new fills" and would
        # let the desk keep resting quotes after an unknown fill history.  The
        # caller must skip placement and retry the whole cycle.
        raise RuntimeError('account-trades listing failed; fill state is unknown') from e
    for t in trades:
        try:
            live_ledger.validate_trade_row(t)
        except (TypeError, ValueError) as exc:
            raise ValueError(f'account-trade row validation failed: {exc}') from exc
        mt = _ts(_g(t, 'matched_at', 'match_time', 'created_at'))
        if mt <= 0:
            raise ValueError('account trade has no usable timestamp')
        status = _trade_status(t)
        if status is None:
            raise ValueError('account trade has no status')
        if (status not in (_FILL_CONFIRMED, _FILL_FAILED)
                and status not in _FILL_PENDING):
            raise ValueError(f'unknown account trade status {status!r}')
        if status == _FILL_FAILED:
            # FAILED is terminal and never creates a position.  A failed maker
            # row may omit maker_orders, so it must be handled before wallet
            # attribution; otherwise one malformed failed row can pin the
            # cursor indefinitely.  Do not token-scope it first: a maker row's
            # top-level asset is the taker's token, while the ledger pending key
            # belongs to our own maker slice and must be cleared by trade id.
            trader_side = str(_g(t, 'trader_side', default='') or '').upper()
            if (trader_side == 'MAKER'
                    and isinstance(_g(t, 'maker_orders', default=None),
                                   (list, tuple))
                    and _g(t, 'maker_orders', default=None)):
                try:
                    t = live_ledger.attribute_own_fill(t, wallet)
                except ValueError:
                    # Keep the terminal row for trade-id cleanup.  It has no
                    # trusted own-order mapping, so it must not clear an order
                    # signal by the taker's asset/side.
                    pass
            newest = max(newest, mt)
            failed.append(t)
            continue
        # A maker row's top-level asset is the taker's token.  Attribute our
        # own slice before scoping; otherwise a mint match on the opposite
        # outcome can be mistaken for an unrelated manual trade.
        try:
            t = live_ledger.attribute_own_fill(t, wallet)
            live_ledger.validate_trade_row(t)
        except ValueError as exc:
            raise RuntimeError(
                f'account-trade maker attribution failed: {exc}') from exc
        asset = str(_g(t, 'asset_id', 'asset', 'token_id', default='') or '')
        if scope is not None and asset not in scope:
            # Not this desk's token.  Advance over it instead of letting an
            # unrelated manual trade pin our cursor or trigger a protective
            # cancel against a market we do not manage.
            newest = max(newest, mt)
            continue
        if status in _FILL_PENDING:
            pending_ts.append(mt)
            pending.append(t)
            continue
        # Include the boundary second.  The previous strict ``>`` cursor
        # silently dropped a second fill that landed in the same second as the
        # cursor, leaving its opposite quote unprotected until another fill.
        if mt < since:
            continue
        key = _trade_key(t)
        if key in seen:
            newest = max(newest, mt)
            continue
        out.append(t)
        pending_keys.append(key)
        newest = max(newest, mt)
    if pending_ts:
        newest = min(newest, min(pending_ts))
    if advance:
        st['last_trade_ts'] = newest
        st['seen_trade_keys'] = _bounded_keys(seen | set(pending_keys))
        st.pop('_pending_trade_keys', None)
    else:
        st['_pending_ts'] = newest
        st['_pending_trade_keys'] = _bounded_keys(pending_keys)
    if return_pending:
        if return_failed:
            return out, pending, failed
        return out, pending
    if return_failed:
        return out, failed
    return out


def commit_fill_cursor(st):
    """Commit a successful fill-detection pass (cursor + dedup keys)."""
    pending = st.pop('_pending_trade_keys', []) or []
    if pending:
        seen = {tuple(k) if isinstance(k, list) else k
                for k in (st.get('seen_trade_keys') or [])}
        st['seen_trade_keys'] = _bounded_keys(seen | {
            tuple(k) if isinstance(k, list) else k for k in pending})
    if '_pending_ts' in st:
        st['last_trade_ts'] = st.pop('_pending_ts')


def process_fill_batch(client, st, tok=None, ledger=None, cycle=None,
                       pair_cap=None, positions=None, commit=True):
    """Detect, durably book, and protect a batch of account trades.

    The ledger write happens before the cursor is committed.  Protective
    cancels cover both confirmed and pending trades, but only confirmed trades
    are booked.  Startup recovery calls this same function, so a fill that
    happened while the process was down is booked and its opposite quote is
    cancelled before reconciliation/placement.

    ``commit=False`` lets the combined desk defer the cursor until the wallet
    position snapshot actually reflects the booked fill.  A lagging data API
    then keeps the fill re-detectable instead of silently advancing past it.
    """
    scope = managed_tokens_from_state(st, tok=tok, ledger=ledger)
    detected = detect_new_fills(
        client, st, advance=False, return_pending=True,
        return_failed=True, managed_tokens=scope)
    if isinstance(detected, tuple) and len(detected) >= 3:
        fills, pending, failed = detected[:3]
    elif isinstance(detected, tuple):
        fills, pending = detected
        failed = []
    else:
        fills, pending, failed = detected, [], []
    if ledger is not None:
        import live_ledger
        known = {tuple(_trade_key(trade))
                 for trade in list(fills) + list(pending) + list(failed)}
        for trade in live_ledger.open_pending_trades(ledger):
            key = tuple(trade.get('trade_key') or ())
            if key and key not in known:
                pending.append(trade)
                known.add(key)
        if pending:
            pending_ts = []
            for trade in pending:
                ts = _ts(_g(trade, 'matched_at', 'match_time', 'created_at',
                            'timestamp'))
                if ts > 0:
                    pending_ts.append(float(ts))
            if pending_ts:
                floor = min(pending_ts)
                if '_pending_ts' in st:
                    st['_pending_ts'] = min(float(st['_pending_ts']), floor)
                else:
                    st['_pending_ts'] = min(
                        float(st.get('last_trade_ts') or floor), floor)
    ledger_error = None
    if ledger is not None:
        for trade in pending:
            try:
                ledger.record_pending_trade(trade, cycle=cycle)
            except Exception as exc:
                ledger_error = exc
        for trade in fills:
            try:
                ledger.record_fill(trade, cycle=cycle)
            except Exception as exc:
                ledger_error = exc
        for trade in failed:
            try:
                ledger.record_failed_trade(trade, cycle=cycle)
            except Exception as exc:
                ledger_error = exc
        try:
            ledger.append(
                'cycle_fills',
                dict(confirmed=len(fills), pending=len(pending),
                     confirmed_keys=[list(_trade_key(f)) for f in fills],
                     pending_keys=[list(_trade_key(f)) for f in pending]),
                cycle=cycle)
        except Exception as exc:
            ledger_error = exc
    protected = True
    decision_positions = None
    if pair_cap is not None:
        positions_known = positions is not None
        if positions is None and ledger is not None:
            snapshot = ledger.latest('position_snapshot')
            if snapshot:
                positions = inventory_from_positions(
                    (snapshot.get('data') or {}).get('positions') or ())
                positions_known = True
        if positions_known:
            decision_positions = {
                str(cond).lower(): dict(pos)
                for cond, pos in (positions or {}).items()
            }
    for trade in list(fills) + list(pending):
        if str(_g(trade, 'side', default='') or '').upper() == 'SELL':
            # Flatten/exit fills do not create a naked BUY leg to protect.
            continue
        filled_avg = (_fill_leg_avg(trade, decision_positions)
                      if pair_cap is not None and decision_positions is not None
                      else None)
        cancel_status = None
        used_fallback = False
        try:
            cancel_status = cancel_opposite(client, tok or {}, trade,
                                            st.get('tok_pairs'),
                                            pair_cap=pair_cap,
                                            filled_avg=filled_avg,
                                            ledger=ledger)
            if cancel_status == -1:
                # A single token-wide cancel can fail transiently.  Leaving the
                # stale opposite quote resting would allow a pair above $1.
                # Fall back to cancelling every managed order and verify the
                # result before allowing the fill cursor to advance.
                fallback_n, fallback_ok = cancel_open_orders_for_tokens(
                    client, scope, ledger=ledger, cycle=cycle,
                    reason='protective_cancel_fallback', state=st)
                if scope and fallback_ok:
                    cancel_status = 1
                    used_fallback = True
                    print(f'  protective cancel fallback: cancelled '
                          f'{fallback_n} managed order(s)')
                else:
                    protected = False
        except Exception as exc:
            protected = False
            cancel_status = -1
            print('  cancel_opposite raised:', type(exc).__name__,
                  str(exc)[:120])
        if ledger is not None:
            try:
                ledger.append(
                    'protective_cancel',
                    dict(trade_key=list(_trade_key(trade)),
                         asset_id=str(_g(trade, 'asset_id', 'asset',
                                          default='') or ''),
                         result=cancel_status,
                         protected=cancel_status in (0, 1),
                         fallback=used_fallback),
                    cycle=cycle,
                    key=('protective_cancel', cycle,
                         tuple(_trade_key(trade)), cancel_status,
                         cancel_status in (0, 1)))
            except Exception as exc:
                ledger_error = exc
        if pair_cap is not None and decision_positions is not None:
            _apply_fill_to_inventory(decision_positions, trade)
    if protected and ledger_error is None and (commit or not fills):
        # Pending-only/no-fill passes can safely advance to the held boundary;
        # pending keys are deliberately not added to ``seen_trade_keys``.
        commit_fill_cursor(st)
    elif protected and ledger_error is None:
        # The combined desk defers a confirmed-fill cursor until the wallet
        # position snapshot reflects it.  Keep ``_pending_ts`` so its later
        # commit_fill_cursor() call can advance the cursor.
        pass
    else:
        st.pop('_pending_ts', None)
        st.pop('_pending_trade_keys', None)
    if ledger_error is not None:
        raise RuntimeError(
            f'live ledger append failed; placement blocked: '
            f'{type(ledger_error).__name__}: {ledger_error}') from ledger_error
    return dict(fills=fills, pending=pending, failed=failed,
                protected=protected,
                ledger_error=None)


def cancel_opposite(client, tok, fill, pmap=None, pair_cap=None,
                    filled_avg=None, ledger=None):
    """Protect the opposite leg after a fill.

    The paper fill model accepts an opposite-leg print only while the resulting
    pair still locks ``min_edge`` (``shadow.process_prints.cap_ok``).  When
    ``pair_cap`` and ``filled_avg`` are supplied, keep opposite orders that are
    still pair-cap safe and cancel only the unsafe ones.  Without those
    arguments, retain the conservative behavior and cancel every opposite
    order.  Either way a failed or unverifiable cancel returns ``-1``.

    Resolution order:
      1. `pmap` / universe pair map  -> cancel by that exact token id;
      2. fallback: the CLOB gives every order AND trade a `condition_id`, so we
         can still find the market's other leg even when it dropped out of the
         universe (the §60.6 hazard, now on the fill side).
    Returns 1 = protected by cancellation (or the resting orders are proven
    pair-cap safe), 0 = no cancellation was needed for a proven-safe pair, and
    -1 = protection could not be proven (including an empty order listing).
    """
    asset = str(_g(fill, 'asset_id', 'asset', default='') or '')
    try:
        owned = _ledger_owned_orders(ledger)
    except Exception as exc:
        print('  cancel_opposite: order ownership is unknown:',
              type(exc).__name__, str(exc)[:120])
        return -1
    other = None
    pairs = dict(pmap or {})
    for cond, t in (tok or {}).items():
        if cond == '_end' or not t:
            continue
        pairs.setdefault(str(t[0]), str(t[1]))
        pairs.setdefault(str(t[1]), str(t[0]))
    other = pairs.get(asset)

    if other:
        try:
            before = [o for o in sdk_items_complete(
                client.list_open_orders(asset_id=other))
                if str(_g(o, 'asset_id', 'token_id', default='')) == str(other)]
            if not before:
                print(f"  fill {asset[:12]} -> opposite leg {other[:10]} "
                      "listing is empty; protection is NOT proven")
                return -1
            if owned is not None:
                expected_ids = {
                    order_id for order_id, meta in owned.items()
                    if meta.get('asset_id') == str(other)}
                visible_ids = {
                    str(_g(order, 'id', 'order_id', default=''))
                    for order in before
                    if _g(order, 'id', 'order_id', default=None)}
                missing = expected_ids - visible_ids
                if missing:
                    print(f"  fill {asset[:12]} -> owned opposite order(s) "
                          f"are not visible ({len(missing)}); NOT protected")
                    return -1
                before = [order for order in before
                          if str(_g(order, 'id', 'order_id', default=''))
                          in expected_ids]
                if not before:
                    print(f"  fill {asset[:12]} -> no strategy-owned opposite "
                          "orders on the shared wallet; manual orders left alone")
                    return 0
            if pair_cap is not None and filled_avg is not None:
                cap = float(pair_cap)
                unsafe = []
                for order in before:
                    price = _num(_g(order, 'price', default=None), None)
                    if price is None or not math.isfinite(price):
                        unsafe.append(order)   # cannot prove it is safe
                    elif filled_avg + price > cap + 1e-9:
                        unsafe.append(order)
                if not unsafe:
                    print(f"  fill {asset[:12]} -> opposite leg {other[:10]} "
                          "is still pair-cap safe; left resting")
                    return 0
                order_ids = []
                for order in unsafe:
                    oid = _g(order, 'id', 'order_id')
                    if not oid:
                        print(f"  fill {asset[:12]} -> unsafe opposite order "
                              "has no id; NOT protected")
                        return -1
                    order_ids.append(str(oid))
                if not callable(getattr(client, 'cancel_orders', None)):
                    print(f"  fill {asset[:12]} -> client has no cancel_orders; "
                          "NOT protected")
                    return -1
                response = client.cancel_orders(order_ids=order_ids)
                n, fails = cancel_result(response, expected=order_ids)
                if fails:
                    print(f"  fill {asset[:12]} -> opposite-leg cancel REFUSED "
                          f"for {len(fails)} order(s): "
                          f"{list(fails.values())[:2]}")
                    return -1
                remaining = [o for o in sdk_items_complete(
                    client.list_open_orders(asset_id=other))
                    if str(_g(o, 'id', 'order_id', default='')) in order_ids]
                if remaining:
                    print(f"  fill {asset[:12]} -> opposite-leg cancel NOT "
                          f"confirmed; {len(remaining)} unsafe order(s) resting")
                    return -1
                print(f"  fill {asset[:12]} -> cancelled {n} unsafe opposite "
                      f"order(s) on {other[:10]}; safe orders left resting")
                return 1
            if owned is None:
                response = client.cancel_market_orders(token_id=other)
                n, fails = cancel_result(response)
            else:
                order_ids = [str(_g(order, 'id', 'order_id'))
                             for order in before]
                response = client.cancel_orders(order_ids=order_ids)
                n, fails = cancel_result(response, expected=order_ids)
            if fails:
                print(f"  fill {asset[:12]} -> opposite-leg cancel REFUSED for "
                      f"{len(fails)} order(s): {list(fails.values())[:2]}")
                return -1
            remaining = [o for o in sdk_items_complete(
                client.list_open_orders(asset_id=other))
                if str(_g(o, 'asset_id', 'token_id', default='')) == str(other)]
            if owned is not None:
                remaining = [order for order in remaining
                             if str(_g(order, 'id', 'order_id', default=''))
                             in {str(_g(order, 'id', 'order_id'))
                                 for order in before}]
            if remaining:
                print(f"  fill {asset[:12]} -> opposite-leg cancel NOT "
                      f"confirmed; {len(remaining)} order(s) still resting")
                return -1
            print(f"  fill {asset[:12]} -> cancelled {n} resting opposite order(s) "
                  f"on {other[:10]}")
            return 1
        except Exception as e:
            print("  cancel_opposite error:", type(e).__name__, str(e)[:120])
            return -1

    # unknown token: fall back to the trade's own condition id
    cond = _g(fill, 'condition_id', 'conditionId', 'market')
    if not cond:
        print(f"  fill {asset[:12]} -> UNKNOWN pair and no condition id; "
              "opposite leg cannot be proven protected")
        return -1
    try:
        all_orders = list(sdk_items_complete(client.list_open_orders()))
    except Exception as e:
        print("  cancel_opposite: list_open_orders failed:", type(e).__name__, str(e)[:120])
        return -1
    if not all_orders:
        print(f"  fill {asset[:12]} -> condition order listing is empty; "
              "protection is NOT proven")
        return -1
    if owned is not None:
        expected_ids = {
            order_id for order_id, meta in owned.items()
            if str(meta.get('condition_id') or '').lower() == str(cond).lower()}
        visible_ids = {
            str(_g(order, 'id', 'order_id', default=''))
            for order in all_orders
            if _g(order, 'id', 'order_id', default=None)}
        if expected_ids - visible_ids:
            print(f"  fill {asset[:12]} -> owned condition order(s) are not "
                  "visible; NOT protected")
            return -1
        orders = [order for order in all_orders
                  if str(_g(order, 'id', 'order_id', default=''))
                  in expected_ids]
        if not orders:
            print(f"  fill {asset[:12]} -> no strategy-owned condition orders; "
                  "manual orders left alone")
            return 0
    else:
        orders = [
            order for order in all_orders
            if str(_g(order, 'condition_id', 'conditionId', default=''))
            == str(cond)]
        if not orders:
            print(f"  fill {asset[:12]} -> condition order listing is empty; "
                  "protection is NOT proven")
            return -1
    if any(not _g(o, 'id', 'order_id') for o in orders):
        print(f"  fill {asset[:12]} -> condition cancel has an order without id; "
              "NOT protected")
        return -1
    try:
        order_ids = [str(_g(o, 'id', 'order_id')) for o in orders]
        n, fails = cancel_result(client.cancel_orders(order_ids=order_ids),
                                 expected=order_ids)
        if fails:
            print(f"  fill {asset[:12]} -> condition cancel REFUSED for {len(fails)} "
                  f"order(s): {list(fails.values())[:2]}")
            return -1
        # The response is not proof that the book has caught up.  Re-list the
        # condition and fail closed if any supposedly cancelled order remains.
        try:
            remaining = [o for o in sdk_items_complete(client.list_open_orders())
                         if str(_g(o, 'id', 'order_id', default=''))
                         in set(order_ids)]
        except Exception as e:
            print(f"  fill {asset[:12]} -> condition cancel verification failed:",
                  type(e).__name__, str(e)[:120])
            return -1
        if remaining:
            print(f"  fill {asset[:12]} -> condition cancel NOT confirmed; "
                  f"{len(remaining)} order(s) still resting")
            return -1
        print(f"  fill {asset[:12]} -> cancelled {n} order(s) on the same condition")
        return 1
    except Exception as e:
        print("  cancel_opposite error:", type(e).__name__, str(e)[:120])
        return -1


def _order_key(o):
    """(token, price) key for both an SDK order object and a plain intent dict."""
    if isinstance(o, dict):
        tok = o.get('token', o.get('asset_id', ''))
        px = o.get('price', 0)
    else:
        tok = getattr(o, 'asset_id', '')
        px = getattr(o, 'price', 0)
    return (str(tok), round(float(px or 0), 4))


def _remaining_strict(o):
    """Shares still resting on an open order, or None if the row is unusable.

    The SDK's OpenOrder carries ``original_size`` and ``size_matched``; a
    partial fill leaves ``remaining = original - matched``.  Older fakes may
    carry ``remaining_size`` or ``size`` directly.  A malformed field must not
    be interpreted as zero: doing so could make the desk place a duplicate
    quote or understate resting collateral.
    """
    v = _g(o, 'remaining_size', default=None)
    if v is not None:
        try:
            out = float(v)
        except (TypeError, ValueError, OverflowError):
            return None
        return max(0.0, out) if math.isfinite(out) else None
    orig = _g(o, 'original_size', default=None)
    if orig is not None:
        try:
            orig = float(orig)
        except (TypeError, ValueError, OverflowError):
            return None
        matched = _g(o, 'size_matched', default=None)
        try:
            matched = 0.0 if matched is None else float(matched)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(orig) or not math.isfinite(matched):
            return None
        return max(0.0, orig - matched)
    # Older clients expose only `size`; in that shape it IS the remainder.
    v = _g(o, 'size', default=None)
    if v is None:
        return None
    try:
        out = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return max(0.0, out) if math.isfinite(out) else None


def _matched_size_strict(o):
    """Known matched shares on an open order, or None when malformed."""
    raw = _g(o, 'size_matched', default=None)
    if raw is None:
        return 0.0
    try:
        out = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if math.isfinite(out) and out >= 0.0 else None


def _record_partial_fill_guards(ledger, state, orders, cycle=None):
    rows = {}
    for order in orders:
        order_id = str(_g(order, 'id', 'order_id', default='') or '')
        matched = _matched_size_strict(order)
        if not order_id or matched is None or matched <= 1e-9:
            continue
        rows[order_id] = dict(
            order_id=order_id,
            asset_id=_text_value(_g(order, 'asset_id', 'token_id',
                                   default='')) or None,
            condition_id=_text_value(_g(order, 'condition_id', 'conditionId',
                                        default='')) or None,
            matched=matched)
    if not rows:
        return True
    if state is not None:
        active = {
            str(row.get('order_id')): dict(row)
            for row in (state.get('_partial_fill_guards') or ())
            if isinstance(row, dict) and row.get('order_id')}
        active.update(rows)
        state['_partial_fill_guards'] = list(active.values())
    if ledger is None:
        return False
    try:
        ledger.append('partial_fill_guard', dict(guards=list(rows.values())),
                      cycle=cycle)
        return True
    except Exception as exc:
        print('  partial-fill guard ledger append failed:',
              type(exc).__name__, str(exc)[:120])
        return False


def _order_is_terminal(o):
    """Whether an order-status response proves the order can no longer rest."""
    status = str(_g(o, 'status', default='') or '').upper()
    if status in ('CANCELED', 'CANCELLED', 'FILLED', 'CLOSED', 'EXPIRED'):
        return True
    if status in ('MATCHED', 'COMPLETED'):
        remaining = _remaining_strict(o)
        return remaining is not None and remaining <= 1e-9
    return False


def _remaining(o):
    """Backward-compatible numeric remainder; unknown rows become zero."""
    out = _remaining_strict(o)
    return 0.0 if out is None else out


def _is_buy_order(o):
    return str(_g(o, 'side', default='BUY') or 'BUY').upper() == 'BUY'


def resting_buy_collateral(open_orders, tokens=None):
    """pUSD reserved by resting BUY orders, or None if a row is unusable.

    The CLOB's available-order formula subtracts ``original_size -
    size_matched`` for every open BUY from the wallet collateral balance.
    This helper makes that reservation explicit and uses the same SDK fields
    as ``reconcile``.  ``tokens`` restricts the calculation to a token set.
    """
    wanted = None if tokens is None else {str(token) for token in tokens
                                           if token}
    total = 0.0
    for order in open_orders or ():
        if not _is_buy_order(order):
            continue
        asset = _text_value(_g(order, 'asset_id', 'token_id', default=None))
        if wanted is not None and asset not in wanted:
            continue
        price = _num(_g(order, 'price', default=None), None)
        remaining = _remaining_strict(order)
        if (price is None or remaining is None or not math.isfinite(price)
                or price < 0.0 or price > 1.0):
            return None
        total += price * remaining
    return total


def _original_size(o):
    """Original submitted size of an open order (not its residual)."""
    v = _g(o, 'original_size', 'size', default=None)
    if v is not None:
        try:
            return max(0.0, float(v))
        except (TypeError, ValueError):
            pass
    return _remaining(o)


def _sleeve_key(sizes):
    return tuple(sorted((str(k), round(float(v), 6))
                        for k, v in (sizes or {}).items()))


def _meta_key(key):
    return f'{key[0]}|{round(float(key[1]), 8):.8f}'


ORDER_BATCH_SIZE = 15
AMBIGUOUS_ORDER_SETTLE_DELAYS = (0.0, 0.25, 0.5, 1.0)


def _ambiguous_visible_order_ids(client, tokens, *, delays=None, sleep_fn=None):
    """Order ids visible on ``tokens`` over a short settle window.

    Returns ``(ids, malformed)``.  ``malformed`` is True when an order on a
    target token has no id, because that order cannot be cancelled safely.
    A listing error is represented by ``ids=None`` and must fail closed.
    """
    wanted = {str(token) for token in (tokens or ()) if token}
    if not wanted:
        return [], False
    sleep_fn = sleep_fn or time.sleep
    for delay in delays or AMBIGUOUS_ORDER_SETTLE_DELAYS:
        if delay > 0:
            sleep_fn(delay)
        try:
            raw = client.list_open_orders()
            if raw is None:
                print('  ambiguous order visible check returned no listing')
                return None, False
            rows = sdk_items_complete(raw)
        except Exception as exc:
            print('  ambiguous order visible check failed:',
                  type(exc).__name__, str(exc)[:120])
            return None, False
        matching = [
            row for row in rows
            if str(_g(row, 'asset_id', 'token_id', default='')) in wanted
        ]
        if any(not _g(row, 'id', 'order_id', default=None) for row in matching):
            return [], True
        ids = [str(_g(row, 'id', 'order_id')) for row in matching
               if _g(row, 'id', 'order_id', default=None)]
        if ids:
            return ids, False
    return [], False


def _ambiguous_guard_state(state):
    """Return the mutable, JSON-safe token -> order-id ambiguity map."""
    if state is None:
        return None
    guards = state.get('_ambiguous_order_guards')
    if not isinstance(guards, dict):
        guards = {}
        state['_ambiguous_order_guards'] = guards
    return guards


def _ambiguous_guard_parts(order_ids):
    """Split a guard value into known ids and its unknown-order sentinel."""
    if not isinstance(order_ids, (list, tuple, set)):
        return set(), True
    values = list(order_ids)
    known = {str(order_id) for order_id in values
             if order_id is not None and str(order_id)}
    unknown = (not values or any(
        order_id is None or str(order_id) == _AMBIGUOUS_UNKNOWN_ORDER_ID
        for order_id in values))
    return known, unknown


def _encode_ambiguous_guard(order_ids, unknown=False):
    order_ids = sorted({str(order_id) for order_id in (order_ids or ())
                        if order_id})
    if unknown and order_ids:
        return [_AMBIGUOUS_UNKNOWN_ORDER_ID, *order_ids]
    return order_ids


def _remember_ambiguous_order_guard(state, tokens, order_ids=()):
    """Keep an ambiguity guard in state even when its ledger append fails."""
    guards = _ambiguous_guard_state(state)
    if guards is None:
        return
    ids = {str(order_id) for order_id in (order_ids or ()) if order_id}
    for token in {str(token) for token in (tokens or ()) if token}:
        if token in guards:
            existing, unknown = _ambiguous_guard_parts(guards[token])
        else:
            existing, unknown = set(), False
        if not ids:
            unknown = True
        guards[token] = _encode_ambiguous_guard(existing | ids, unknown)


def _forget_ambiguous_order_guard(state, tokens, order_ids=None):
    guards = _ambiguous_guard_state(state)
    if guards is None:
        return
    wanted = {str(token) for token in (tokens or ()) if token}
    clear_ids = (None if order_ids is None else
                 {str(order_id) for order_id in order_ids if order_id})
    for token in wanted:
        if clear_ids is None:
            guards.pop(token, None)
            continue
        if token not in guards:
            continue
        existing, unknown = _ambiguous_guard_parts(guards.get(token))
        remaining = existing - clear_ids
        if remaining or unknown:
            guards[token] = _encode_ambiguous_guard(remaining, unknown)
        else:
            guards.pop(token, None)
    if not guards:
        state.pop('_ambiguous_order_guards', None)


def _active_ambiguous_guards(state):
    guards = (state or {}).get('_ambiguous_order_guards')
    if not isinstance(guards, dict) or not guards:
        return {}
    active = {}
    for token, order_ids in guards.items():
        if not token:
            continue
        known, unknown = _ambiguous_guard_parts(order_ids)
        active[str(token)] = _encode_ambiguous_guard(known, unknown)
    return active


def _ambiguous_guard_read_failures(state):
    raw = (state or {}).get('_ambiguous_guard_read_failures')
    if not isinstance(raw, dict):
        return set()
    return {str(token) for token, failed in raw.items() if failed}


def _mark_ambiguous_guard_read_failures(state, tokens):
    if state is None:
        return
    failed = _ambiguous_guard_read_failures(state)
    failed.update(str(token) for token in (tokens or ()) if token)
    if failed:
        state['_ambiguous_guard_read_failures'] = {
            token: True for token in sorted(failed)}
    else:
        state.pop('_ambiguous_guard_read_failures', None)


def _clear_ambiguous_guard_read_failures(state, tokens):
    if state is None:
        return
    failed = _ambiguous_guard_read_failures(state)
    failed.difference_update(str(token) for token in (tokens or ()) if token)
    if failed:
        state['_ambiguous_guard_read_failures'] = {
            token: True for token in sorted(failed)}
    else:
        state.pop('_ambiguous_guard_read_failures', None)


def _merge_ambiguous_guards(*maps):
    merged = {}
    for guards in maps:
        for token, order_ids in (guards or {}).items():
            token = str(token)
            known, unknown = _ambiguous_guard_parts(order_ids)
            existing, existing_unknown = merged.get(token, (set(), False))
            merged[token] = (existing | known, existing_unknown or unknown)
    return {token: _encode_ambiguous_guard(known, unknown)
            for token, (known, unknown) in merged.items()}


def _record_ambiguous_order_guard(ledger, tokens, cycle=None, order_ids=(),
                                  state=None):
    """Persist a token-scoped ambiguity guard until a later listing proves safe."""
    wanted = sorted({str(token) for token in (tokens or ()) if token})
    if not wanted:
        return False
    ids = sorted({str(order_id) for order_id in (order_ids or ())
                  if order_id})
    _remember_ambiguous_order_guard(state, wanted, ids)
    if ledger is None:
        return False
    try:
        ledger.append(
            'ambiguous_order_guard',
            dict(tokens=wanted, order_ids=ids,
                 reason='open-order absence is not yet proven'),
            cycle=cycle,
            key=('ambiguous_order_guard', tuple(wanted), tuple(ids), cycle))
        return True
    except Exception as exc:
        print('  ambiguous order guard ledger append failed:',
              type(exc).__name__, str(exc)[:120])
        return False


def _clear_ambiguous_order_guard(ledger, tokens, cycle=None, state=None,
                                 order_ids=None):
    wanted = sorted({str(token) for token in (tokens or ()) if token})
    if not wanted:
        return True
    clear_ids = None
    if order_ids is not None:
        clear_ids = (sorted({str(order_id) for order_id in order_ids
                             if order_id}) or None)
    if ledger is None:
        _forget_ambiguous_order_guard(state, wanted, clear_ids)
        return True
    try:
        data = dict(tokens=wanted)
        if clear_ids is not None:
            data['order_ids'] = clear_ids
        key = ('ambiguous_order_cleared', tuple(wanted), cycle)
        if clear_ids is not None:
            key = ('ambiguous_order_cleared', tuple(wanted),
                   tuple(clear_ids), cycle)
        ledger.append(
            'ambiguous_order_cleared', data, cycle=cycle, key=key)
        _forget_ambiguous_order_guard(state, wanted, clear_ids)
        return True
    except Exception as exc:
        print('  ambiguous order guard clear failed:',
              type(exc).__name__, str(exc)[:120])
        return False


def resolve_ambiguous_order_guards(client, ledger, cycle=None, state=None):
    """Resolve durable ambiguity guards with a later open-order listing."""
    import live_ledger
    state_active = _active_ambiguous_guards(state)
    ledger_active = {}
    guard_read_failed = False
    if ledger is not None:
        try:
            ledger_active = live_ledger.open_order_ambiguities(ledger)
        except Exception as exc:
            print('  ambiguous order guard read failed:',
                  type(exc).__name__, str(exc)[:120])
            guard_read_failed = True
    active = _merge_ambiguous_guards(state_active, ledger_active)
    if not active:
        return not guard_read_failed, {}
    wanted = set(active)
    if guard_read_failed:
        _mark_ambiguous_guard_read_failures(state, wanted)
    try:
        raw = client.list_open_orders()
        if raw is None:
            raise RuntimeError('open-order listing returned no data')
        rows = sdk_items_complete(raw)
    except Exception as exc:
        print('  ambiguous order guard listing failed:',
              type(exc).__name__, str(exc)[:120])
        return False, active
    visible = set()
    for row in rows:
        token = str(_g(row, 'asset_id', 'token_id', default=''))
        if not token:
            # A malformed row cannot prove either presence or absence for a
            # guarded token.  Keep every guard until the listing is complete.
            return False, active
        if token in wanted:
            visible.add(token)

    if visible:
        # A mixed listing only proves state for the tokens it actually shows.
        # Resolve each visible token independently and leave lagging tokens
        # guarded for a later authoritative listing.
        for token in sorted(visible):
            order_ids = list(active.get(token) or ())
            required_order_id = (order_ids[0] if len(order_ids) == 1 else None)
            if guard_read_failed:
                order_ids.append(_AMBIGUOUS_UNKNOWN_ORDER_ID)
            _cancel_ambiguous_batch(
                client, {token}, ledger=ledger, cycle=cycle, state=state,
                require_visible=True, required_order_id=required_order_id,
                guarded_order_ids=order_ids)
    else:
        # An empty listing cannot prove whether a timed-out submission was never
        # accepted or is merely invisible due to API lag.  Retain the guard
        # until a later non-empty view lets us cancel and verify an exact order.
        read_failures = _ambiguous_guard_read_failures(state)
        for token in sorted(wanted):
            if guard_read_failed:
                # We cannot know whether the ledger contains an order-id guard
                # that state does not.  Keep an unknown sentinel durable rather
                # than treating an unreadable history as a clean listing.
                _record_ambiguous_order_guard(
                    ledger, {token}, cycle=cycle, state=state)
                continue
            known, unknown = _ambiguous_guard_parts(active.get(token))
            # A sentinel caused solely by an unreadable guard history can be
            # cleared after a later authoritative empty listing; a genuine
            # unknown order sentinel must survive until a visible order is
            # cancelled and verified.
            if unknown and not known and token in read_failures:
                if _clear_ambiguous_order_guard(
                        ledger, {token}, cycle=cycle, state=state):
                    _clear_ambiguous_guard_read_failures(state, {token})
                continue
            # A known id that vanished may simply be lagging; an empty sentinel
            # means even the order id is unknown.  Only a visible
            # cancel/verification pass can clear either guard.
            _record_ambiguous_order_guard(
                ledger, {token}, cycle=cycle, order_ids=known, state=state)

    remaining_state = _active_ambiguous_guards(state)
    remaining_ledger = {}
    if ledger is not None:
        try:
            remaining_ledger = live_ledger.open_order_ambiguities(ledger)
        except Exception as exc:
            print('  ambiguous order guard re-read failed:',
                  type(exc).__name__, str(exc)[:120])
            return False, _merge_ambiguous_guards(remaining_state, active)
    remaining = _merge_ambiguous_guards(remaining_state, remaining_ledger)
    return not remaining and not guard_read_failed, remaining


def _cancel_ambiguous_batch(client, tokens, ledger=None, cycle=None, *, state=None,
                            sleep_fn=None, require_visible=False,
                            required_order_id=None, guarded_order_ids=()):
    """Cancel orders on tokens whose batch response was lost.

    ``post_orders`` can time out after the exchange accepted some or all of the
    signed orders.  Waiting for the next open-order listing is unsafe when that
    listing lags: a retry could place a second copy.  Cancel and verify every
    order visible on the affected tokens before returning control.  An empty or
    unverifiable token view persists an ambiguity guard and fails closed; a
    later open-order listing must clear that guard before placement resumes.
    When ``required_order_id`` is supplied, that exact id must be present in
    the token view before the fallback may cancel and claim cleanup.
    ``guarded_order_ids`` tracks same-token ambiguity per order: resolved ids
    are cleared individually and any unseen id keeps the token guarded.
    """
    wanted = {str(token) for token in (tokens or ()) if token}
    if not wanted:
        return True
    guarded_ids = set()
    guard_unknown = False
    if guarded_order_ids:
        guarded_ids, guard_unknown = _ambiguous_guard_parts(
            guarded_order_ids)
    state_guards = _active_ambiguous_guards(state)
    ledger_guards = {}
    guard_read_failed = False
    if ledger is not None:
        import live_ledger
        try:
            ledger_guards = live_ledger.open_order_ambiguities(ledger)
        except Exception as exc:
            print('  ambiguous batch cleanup: guard read failed:',
                  type(exc).__name__, str(exc)[:120])
            guard_read_failed = True
    guard_unknown = guard_unknown or guard_read_failed
    existing = _merge_ambiguous_guards(state_guards, ledger_guards)
    for token in wanted:
        if token not in existing:
            continue
        known, unknown = _ambiguous_guard_parts(existing[token])
        guarded_ids.update(known)
        guard_unknown = guard_unknown or unknown
    if required_order_id is not None and str(required_order_id):
        guarded_ids.add(str(required_order_id))
    guard_ids = tuple(sorted(guarded_ids))
    ids, malformed = _ambiguous_visible_order_ids(
        client, wanted, sleep_fn=sleep_fn)
    if ids is None:
        print('  ambiguous batch cleanup: open-order listing failed')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=guard_ids,
            state=state)
        return False
    if malformed:
        print('  ambiguous batch cleanup: an order on the target token has no id')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=guard_ids,
            state=state)
        return False
    if not ids:
        # A bounded empty view is not durable proof of absence: either the
        # request was accepted but visibility lagged, or the order was never
        # accepted.  Persist the ambiguity and require a later listing before
        # placement can resume.
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=guard_ids,
            state=state)
        return False
    if guarded_ids and not (guarded_ids & set(ids)):
        print('  ambiguous batch cleanup: no guarded order id is visible')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=guard_ids, state=state)
        return False
    if required_order_id is not None and str(required_order_id) not in ids:
        print('  ambiguous batch cleanup: accepted order id is not visible')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=guard_ids,
            state=state)
        return False
    ledger_ok = True
    if ledger is not None:
        try:
            ledger.record_cancel_request(ids, cycle=cycle,
                                         reason='ambiguous_order_batch')
        except Exception as exc:
            ledger_ok = False
            print('  ambiguous batch cleanup: ledger request failed:',
                  type(exc).__name__, str(exc)[:120])
    try:
        response = client.cancel_orders(order_ids=ids)
    except Exception as exc:
        print('  ambiguous batch cleanup: cancel failed:',
              type(exc).__name__, str(exc)[:120])
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=guard_ids,
            state=state)
        return False
    n, fails = cancel_result(response, expected=ids)
    if ledger is not None:
        try:
            canceled = _g(response, 'canceled', default=()) or ()
            ledger.record_cancel_result(ids, canceled, fails, cycle=cycle)
        except Exception as exc:
            ledger_ok = False
            print('  ambiguous batch cleanup: ledger result failed:',
                  type(exc).__name__, str(exc)[:120])
    if fails or n < len(ids):
        print('  ambiguous batch cleanup: cancel not confirmed:',
              len(fails), 'failure(s),', n, 'canceled')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=guard_ids,
            state=state)
        return False
    remaining, malformed = _ambiguous_visible_order_ids(
        client, wanted, sleep_fn=sleep_fn)
    if remaining is None:
        print('  ambiguous batch cleanup: verification listing failed')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=guard_ids,
            state=state)
        return False
    if malformed:
        print('  ambiguous batch cleanup: an order on the target token has no id')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=guard_ids,
            state=state)
        return False
    if remaining:
        print('  ambiguous batch cleanup: orders still visible:', len(remaining))
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=guard_ids,
            state=state)
        return False
    if not ledger_ok:
        print('  ambiguous batch cleanup: cancel confirmed but ledger evidence '
              'is incomplete')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=guard_ids,
            state=state)
        return False
    if guard_unknown and (guarded_ids or guard_read_failed):
        if ledger is not None:
            if not _record_ambiguous_order_guard(
                    ledger, wanted, cycle=cycle, order_ids=(), state=state):
                return False
        else:
            _remember_ambiguous_order_guard(state, wanted)
        resolved_ids = sorted(guarded_ids & set(ids))
        if resolved_ids and not _clear_ambiguous_order_guard(
                ledger, wanted, cycle=cycle, state=state,
                order_ids=resolved_ids):
            return False
        return False
    if guarded_ids:
        resolved_ids = sorted(guarded_ids & set(ids))
        if not _clear_ambiguous_order_guard(
                ledger, wanted, cycle=cycle, state=state,
                order_ids=resolved_ids):
            return False
        if guarded_ids - set(resolved_ids):
            return False
    elif not _clear_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, state=state):
        return False
    return True


def _cancel_order_ids_and_verify(client, order_ids, ledger=None, cycle=None, *,
                                 reason='order_result_ledger_failure',
                                 sleep_fn=None):
    """Cancel exact order ids and prove they left the open-order view.

    This is used when the exchange accepted an order but its result could not
    be durably recorded.  Exact ids are cancelled first so unrelated resting
    orders on the same token are not disturbed.
    """
    ids = list(dict.fromkeys(str(x) for x in (order_ids or ()) if x))
    if not ids:
        return False
    ledger_ok = True
    if ledger is not None:
        try:
            ledger.record_cancel_request(ids, cycle=cycle, reason=reason)
        except Exception as exc:
            ledger_ok = False
            print('  accepted-order cleanup: ledger request failed:',
                  type(exc).__name__, str(exc)[:120])
    try:
        response = client.cancel_orders(order_ids=ids)
    except Exception as exc:
        print('  accepted-order cleanup: cancel failed:',
              type(exc).__name__, str(exc)[:120])
        return False
    n, fails = cancel_result(response, expected=ids)
    if ledger is not None:
        try:
            canceled = _g(response, 'canceled', default=()) or ()
            ledger.record_cancel_result(ids, canceled, fails, cycle=cycle)
        except Exception as exc:
            ledger_ok = False
            print('  accepted-order cleanup: ledger result failed:',
                  type(exc).__name__, str(exc)[:120])
    if fails or n < len(ids):
        print('  accepted-order cleanup: cancel not confirmed:',
              len(fails), 'failure(s),', n, 'canceled')
        return False

    sleep_fn = sleep_fn or time.sleep
    last_visible = set()
    for delay in AMBIGUOUS_ORDER_SETTLE_DELAYS:
        if delay > 0:
            sleep_fn(delay)
        try:
            raw = client.list_open_orders()
            if raw is None:
                print('  accepted-order cleanup: verification returned no '
                      'listing')
                return False
            rows = sdk_items_complete(raw)
        except Exception as exc:
            print('  accepted-order cleanup: verification listing failed:',
                  type(exc).__name__, str(exc)[:120])
            return False
        last_visible = {
            str(_g(row, 'id', 'order_id', default='')) for row in rows
            if _g(row, 'id', 'order_id', default=None)
        } & set(ids)
    if last_visible:
        print('  accepted-order cleanup: orders still visible:', len(last_visible))
        return False
    if not ledger_ok:
        print('  accepted-order cleanup: cancel confirmed but ledger evidence '
              'is incomplete')
        return False
    return True


def _cleanup_accepted_order(client, intent, response, ledger=None, cycle=None, *,
                            sleep_fn=None, state=None):
    """Fail-closed cleanup for an accepted order whose result write failed."""
    order_id = _g(response, 'order_id', default=None)
    if order_id:
        if _cancel_order_ids_and_verify(
                client, [order_id], ledger=ledger, cycle=cycle,
                sleep_fn=sleep_fn):
            return True
        print('  accepted-order cleanup: exact-id cancel failed; '
              'falling back to token scope')
    token = intent.get('token')
    if not token:
        print('  accepted-order cleanup: accepted order has neither a usable '
              'order id nor a token id')
        return False
    return _cancel_ambiguous_batch(
        client, [token], ledger=ledger, cycle=cycle, state=state,
        sleep_fn=sleep_fn, require_visible=bool(order_id),
        required_order_id=order_id)


def _resolve_order_inflight(ledger, inflight_id, cycle, reason):
    """Durably close a pre-submit marker after a proven safe outcome."""
    if ledger is None or not inflight_id:
        return True
    try:
        ledger.record_order_inflight_resolved(
            inflight_id, cycle=cycle, reason=reason)
        return True
    except Exception as exc:
        print('  order inflight resolution failed:',
              type(exc).__name__, str(exc)[:120])
        return False


def _place_order_intents(client, to_place, ledger=None, cycle=None, state=None):
    """Submit BUY intents through the official batch endpoint when available.

    ``post_orders`` accepts at most 15 signed orders per request.  Signing is
    local; batching cuts the HTTP round trips from O(quotes) to O(15) without
    changing any order field.  Clients without the batch surface keep the
    single-order path used by older tests/fakes.
    """
    placed = 0
    can_batch = (callable(getattr(client, 'create_limit_order', None))
                 and callable(getattr(client, 'post_orders', None)))

    def record_intent(intent, inflight_id):
        if ledger is None:
            return
        try:
            ledger.record_order_intent(
                intent, cycle=cycle, inflight_id=inflight_id)
        except Exception as ledger_exc:
            print('  ledger order_intent append failed; placement blocked:',
                  type(ledger_exc).__name__, str(ledger_exc)[:120])
            raise RuntimeError(
                'order intent could not be durably recorded') from ledger_exc

    def resolve_many(rows, reason):
        for _intent, _signed, inflight_id in rows:
            if not _resolve_order_inflight(ledger, inflight_id, cycle, reason):
                return False
        return True

    if not can_batch:
        for it, size in to_place:
            intent = dict(it, size=size, side='BUY', post_only=True)
            inflight_id = uuid.uuid4().hex
            record_intent(intent, inflight_id)
            try:
                response = client.place_limit_order(
                    asset_id=str(it['token']), price=it['price'], size=size,
                    side='BUY', post_only=True)
            except Exception as exc:
                print('  order error:', type(exc).__name__, str(exc)[:140])
                ledger_error = None
                if ledger is not None:
                    try:
                        ledger.append(
                            'order_error',
                            dict(condition_id=intent.get('cond'),
                                 asset_id=intent.get('token'),
                                 leg=intent.get('leg'), side='BUY',
                                 price=intent.get('price'), size=size,
                                 error=f'{type(exc).__name__}: {exc}'),
                            cycle=cycle)
                    except Exception as ledger_exc:
                        ledger_error = ledger_exc
                        print('  order error ledger append failed:',
                              type(ledger_exc).__name__, str(ledger_exc)[:120])
                if not _cancel_ambiguous_batch(
                        client, [it.get('token')], ledger=ledger, cycle=cycle,
                        state=state):
                    raise RuntimeError(
                        'ambiguous single order; cleanup was not confirmed')
                if not _resolve_order_inflight(
                        ledger, inflight_id, cycle,
                        'single order cleanup confirmed'):
                    raise RuntimeError(
                        'single-order cleanup completed, but its inflight '
                        'marker could not be durably resolved')
                if ledger_error is not None:
                    raise RuntimeError(
                        'single-order error cleanup completed, but the error '
                        'evidence could not be durably recorded') from ledger_error
                continue
            if ledger is not None:
                try:
                    ledger.record_order_result(
                        intent, response, cycle=cycle,
                        inflight_id=inflight_id)
                except Exception as ledger_exc:
                    cleaned = True
                    if getattr(response, 'ok', False):
                        cleaned = _cleanup_accepted_order(
                            client, intent, response, ledger=ledger, cycle=cycle,
                            state=state)
                    if not cleaned:
                        raise RuntimeError(
                            'order response could not be durably recorded; '
                            'cleanup was not confirmed') from ledger_exc
                    if not _resolve_order_inflight(
                            ledger, inflight_id, cycle,
                            'result ledger failure cleanup confirmed'):
                        raise RuntimeError(
                            'order response cleanup confirmed, but the inflight '
                            'marker could not be durably resolved') from ledger_exc
                    raise RuntimeError(
                        'order response could not be durably recorded; '
                        'cleanup confirmed, placement blocked') from ledger_exc
            if getattr(response, 'ok', False):
                placed += 1
            else:
                print(f"  REJECTED {str(it['token'])[:12]} @{it['price']}: "
                      f"{getattr(response, 'code', '?')} "
                      f"{str(getattr(response, 'message', '') or '')[:90]}")
        return placed

    for start in range(0, len(to_place), ORDER_BATCH_SIZE):
        chunk = to_place[start:start + ORDER_BATCH_SIZE]
        prepared = []
        for it, size in chunk:
            intent = dict(it, size=size, side='BUY', post_only=True)
            try:
                signed = client.create_limit_order(
                    asset_id=str(it['token']), price=it['price'], size=size,
                    side='BUY', post_only=True)
            except Exception as exc:
                print('  order sign error:', type(exc).__name__,
                      str(exc)[:140])
                if ledger is not None:
                    ledger.append(
                        'order_error',
                        dict(condition_id=intent.get('cond'),
                             asset_id=intent.get('token'),
                             leg=intent.get('leg'), side='BUY',
                             price=intent.get('price'), size=size,
                             error=f'{type(exc).__name__}: {exc}'),
                        cycle=cycle)
                continue
            inflight_id = uuid.uuid4().hex
            record_intent(intent, inflight_id)
            prepared.append((intent, signed, inflight_id))
        if not prepared:
            continue
        try:
            responses = list(client.post_orders([row[1] for row in prepared]))
        except Exception as exc:
            message = f'{type(exc).__name__}: {exc}'
            print('  order batch error:', message[:160])
            ledger_error = None
            if ledger is not None:
                try:
                    ledger.append(
                        'order_batch_error',
                        dict(count=len(prepared), error=message,
                             asset_ids=[row[0].get('token') for row in prepared]),
                        cycle=cycle)
                except Exception as ledger_exc:
                    ledger_error = ledger_exc
                    print('  order batch error ledger append failed:',
                          type(ledger_exc).__name__, str(ledger_exc)[:120])
            if not _cancel_ambiguous_batch(
                    client, [row[0].get('token') for row in prepared],
                    ledger=ledger, cycle=cycle, state=state):
                raise RuntimeError(
                    'ambiguous order batch; cleanup was not confirmed')
            if not resolve_many(prepared, 'ambiguous batch cleanup confirmed'):
                raise RuntimeError(
                    'ambiguous order batch cleanup completed, but an inflight '
                    'marker could not be durably resolved')
            if ledger_error is not None:
                raise RuntimeError(
                    'ambiguous order batch cleanup completed, but the error '
                    'ledger evidence could not be durably recorded') from ledger_error
            break
        if len(responses) != len(prepared):
            message = (f'batch response count {len(responses)} != '
                       f'request count {len(prepared)}')
            print('  order batch error:', message)
            ledger_error = None
            if ledger is not None:
                try:
                    ledger.append('order_batch_error',
                                  dict(count=len(prepared), error=message,
                                       asset_ids=[row[0].get('token')
                                                  for row in prepared]),
                                  cycle=cycle)
                except Exception as ledger_exc:
                    ledger_error = ledger_exc
                    print('  order batch error ledger append failed:',
                          type(ledger_exc).__name__, str(ledger_exc)[:120])
            if not _cancel_ambiguous_batch(
                    client, [row[0].get('token') for row in prepared],
                    ledger=ledger, cycle=cycle, state=state):
                raise RuntimeError(
                    'ambiguous order batch response; cleanup was not confirmed')
            if not resolve_many(prepared, 'ambiguous batch response cleanup confirmed'):
                raise RuntimeError(
                    'ambiguous order batch response cleanup completed, but an '
                    'inflight marker could not be durably resolved')
            if ledger_error is not None:
                raise RuntimeError(
                    'ambiguous order batch response cleanup completed, but '
                    'the error ledger evidence could not be durably recorded') from ledger_error
            break
        allowance_retry = []
        result_failures = []
        for (intent, _signed, inflight_id), response in zip(prepared, responses):
            if ledger is not None:
                try:
                    ledger.record_order_result(
                        intent, response, cycle=cycle,
                        inflight_id=inflight_id)
                except Exception as ledger_exc:
                    result_failures.append(
                        (intent, response, inflight_id, ledger_exc))
                    continue
            if getattr(response, 'ok', False):
                placed += 1
            else:
                code = str(getattr(response, 'code', '') or '')
                print(f"  REJECTED {str(intent['token'])[:12]} "
                      f"@{intent['price']}: {code or '?'} "
                      f"{str(getattr(response, 'message', '') or '')[:90]}")
                if code == 'not_enough_balance':
                    allowance_retry.append(intent)
        if result_failures:
            cleanup_ok = True
            for intent, response, inflight_id, _ledger_exc in result_failures:
                if getattr(response, 'ok', False):
                    if not _cleanup_accepted_order(
                            client, intent, response, ledger=ledger, cycle=cycle,
                            state=state):
                        cleanup_ok = False
                        continue
                if not _resolve_order_inflight(
                        ledger, inflight_id, cycle,
                        'result ledger failure cleanup confirmed'):
                    cleanup_ok = False
            first_error = result_failures[0][3]
            if not cleanup_ok:
                raise RuntimeError(
                    'order response could not be durably recorded; '
                    'cleanup was not confirmed') from first_error
            raise RuntimeError(
                'order response could not be durably recorded; '
                'cleanup confirmed, placement blocked') from first_error
        for intent in allowance_retry:
            inflight_id = uuid.uuid4().hex
            record_intent(intent, inflight_id)
            try:
                response = client.place_limit_order(
                    asset_id=str(intent['token']), price=intent['price'],
                    size=intent['size'], side='BUY', post_only=True)
            except Exception as exc:
                ledger_error = None
                if ledger is not None:
                    try:
                        ledger.append(
                            'order_error',
                            dict(condition_id=intent.get('cond'),
                                 asset_id=intent.get('token'),
                                 leg=intent.get('leg'), side='BUY',
                                 price=intent.get('price'), size=intent['size'],
                                 error=f'{type(exc).__name__}: {exc}'),
                            cycle=cycle)
                    except Exception as ledger_exc:
                        ledger_error = ledger_exc
                        print('  allowance retry error ledger append failed:',
                              type(ledger_exc).__name__, str(ledger_exc)[:120])
                if not _cancel_ambiguous_batch(
                        client, [intent.get('token')], ledger=ledger, cycle=cycle,
                        state=state):
                    raise RuntimeError(
                        'ambiguous allowance-retry order; cleanup was not confirmed')
                if not _resolve_order_inflight(
                        ledger, inflight_id, cycle,
                        'allowance retry cleanup confirmed'):
                    raise RuntimeError(
                        'allowance-retry cleanup completed, but its inflight '
                        'marker could not be durably resolved')
                if ledger_error is not None:
                    raise RuntimeError(
                        'allowance-retry error cleanup completed, but the error '
                        'ledger evidence could not be durably recorded') from ledger_error
                continue
            if ledger is not None:
                try:
                    ledger.record_order_result(
                        intent, response, cycle=cycle,
                        inflight_id=inflight_id)
                except Exception as ledger_exc:
                    cleaned = True
                    if getattr(response, 'ok', False):
                        cleaned = _cleanup_accepted_order(
                            client, intent, response, ledger=ledger, cycle=cycle,
                            state=state)
                    if not cleaned:
                        raise RuntimeError(
                            'allowance-retry response could not be durably '
                            'recorded; cleanup was not confirmed') from ledger_exc
                    if not _resolve_order_inflight(
                            ledger, inflight_id, cycle,
                            'allowance retry result cleanup confirmed'):
                        raise RuntimeError(
                            'allowance-retry cleanup confirmed, but its inflight '
                            'marker could not be durably resolved') from ledger_exc
                    raise RuntimeError(
                        'allowance-retry response could not be durably '
                        'recorded; cleanup confirmed, placement blocked') from ledger_exc
            if getattr(response, 'ok', False):
                placed += 1
    return placed


def reconcile(client, intents, live, managed=None, preserve_partial=False,
              quote_meta=None, ledger=None, cycle=None, open_orders=None,
              state=None):
    """Cancel unwanted resting orders and keep wanted quotes at full size.

    `managed` is the set of token ids this strategy owns.  When given, ONLY stale
    orders on managed tokens are cancelled -- orders the account holds in other
    markets (manual trades, other strategies) are left untouched.

    Idempotent by (token, price): an unchanged quote is NOT cancelled/replaced
    (that would forfeit queue priority every cycle).  With
    ``preserve_partial=True`` (the combined paper-parity path), a partially
    filled order keeps its residual size, exactly like ``shadow.py``'s sticky
    interval.  The legacy default top-up behavior remains available for old
    callers/tests; it is not the combined desk's semantics.

    The exchange enforces a minimum order size (5 shares on these markets), so:
      * deficit >= min_size  -> place an incremental order for the deficit;
      * deficit <  min_size  -> cancel the small remainder and place a fresh
                                full-size order (a <min_size top-up would be
                                rejected outright).
    """
    if not live:
        return len(intents)
    if _active_ambiguous_guards(state):
        print("  placement skipped: persisted ambiguous order guard")
        return 0
    if open_orders is None:
        try:
            open_orders = sdk_items_complete(client.list_open_orders())
        except Exception as e:
            print("  list_open_orders error:", str(e)[:120])
            # Treat the listing as UNKNOWN, not empty.  Assuming empty would
            # place a second copy of every quote while the old orders may still
            # be live.
            print("  placement skipped: open-order state is unknown")
            return 0
    else:
        open_orders = list(open_orders)
    owned_orders = None
    active_partial_guards = []
    if ledger is not None and hasattr(ledger, 'events'):
        try:
            durable_orders = live_ledger.unresolved_order_state(ledger)
            owned_orders = _ledger_owned_orders(ledger)
            active_partial_guards = live_ledger.partial_fill_guards(
                ledger, state=state)
        except Exception as exc:
            print('  order lifecycle ledger read failed:',
                  type(exc).__name__, str(exc)[:120])
            print('  placement skipped: durable order state is unknown')
            return 0
        if state is not None:
            if active_partial_guards:
                state['_partial_fill_guards'] = list(active_partial_guards)
            else:
                state.pop('_partial_fill_guards', None)
        if durable_orders.get('inflight'):
            print('  placement skipped: an order submission is still in-flight')
            return 0
        visible_ids = {
            str(_g(o, 'id', 'order_id', default='')) for o in open_orders
            if _g(o, 'id', 'order_id', default=None)
        }
        for accepted in durable_orders.get('accepted') or ():
            order_id = str(accepted.get('order_id') or '')
            if order_id and order_id in visible_ids:
                continue
            get_order = getattr(client, 'get_order', None)
            if not callable(get_order):
                print('  placement skipped: accepted order is not visible and '
                      'cannot be status-checked:', order_id[:12])
                return 0
            try:
                status_row = get_order(order_id=order_id)
            except Exception as exc:
                print('  accepted-order status check failed:',
                      type(exc).__name__, str(exc)[:120])
                return 0
            if status_row is None:
                print('  placement skipped: accepted order status is unknown')
                return 0
            if _order_is_terminal(status_row):
                try:
                    ledger.record_order_terminal(
                        order_id, cycle=cycle, reason='get_order_terminal')
                except Exception as exc:
                    print('  order terminal ledger append failed:',
                          type(exc).__name__, str(exc)[:120])
                    return 0
                continue
            if not _g(status_row, 'asset_id', 'token_id', default=None):
                print('  placement skipped: live accepted order has no asset id')
                return 0
            open_orders.append(status_row)
    planning_orders = open_orders
    if owned_orders is not None:
        planning_orders = [
            order for order in open_orders
            if str(_g(order, 'id', 'order_id', default='')) in owned_orders]
    want = {_order_key(i): float(i['size']) for i in intents}
    min_size = float(CFG.get('min_size', 5) or 5)
    active_partial_ids = {
        str(row.get('order_id')) for row in active_partial_guards
        if row.get('order_id')}
    partial_orders = [order for order in planning_orders
                      if (_matched_size_strict(order) or 0.0) > 1e-9]
    partial_block = bool(active_partial_ids)
    if partial_orders:
        partial_block = True
        if not _record_partial_fill_guards(
                ledger, state, partial_orders, cycle=cycle):
            print('  partial-fill guard is in-memory only; placement remains blocked')

    stale = [o for o in planning_orders
             if (managed is None or str(_g(o, 'asset_id', 'token_id',
                                           default='')) in managed)
             and (not _is_buy_order(o) or _order_key(o) not in want)]
    # Remaining size per wanted quote (stale orders are being cancelled, so they
    # must not count toward the desired size).
    have, by_key = {}, {}
    unknown_remaining = []
    for o in planning_orders:
        if not _is_buy_order(o):
            continue
        k = _order_key(o)
        if k in want:
            remaining = _remaining_strict(o)
            if remaining is None:
                unknown_remaining.append(o)
                continue
            have[k] = have.get(k, 0.0) + remaining
            by_key.setdefault(k, []).append(o)

    if unknown_remaining:
        print('  placement skipped: an open order has an invalid remaining size')
        return 0

    to_cancel = list(stale)
    # Any previously guarded partial order must be cancelled before a later
    # cycle may replace it, even if its quote interval otherwise looks sticky.
    to_cancel.extend(
        order for order in planning_orders
        if str(_g(order, 'id', 'order_id', default='')) in active_partial_ids)
    to_place = []                      # (intent, size)
    for it in intents:
        k = _order_key(it)
        desired = float(it['size'])
        rem = have.get(k, 0.0)
        orders = by_key.get(k, [])
        if preserve_partial:
            # The paper desk keeps an unchanged interval's residual size after
            # a partial fill (sticky=True).  It does NOT top the order back up
            # to its original size; only a changed target (size, sleeve mix,
            # price, or a fully gone order) gets a fresh full-size quote.
            meta = (quote_meta or {}).get(_meta_key(k)) if quote_meta else None
            # Missing metadata cannot prove that the target size/sleeve mix is
            # unchanged (legacy state, state migration, or a crash before the
            # first successful reconcile).  Fail closed: cancel and re-quote at
            # the full target size instead of silently preserving an order we
            # cannot attribute to the current paper interval.
            meta_ok = False
            if meta is not None:
                try:
                    meta_ok = (abs(float(meta.get('size', -1)) - desired) <= 1e-9
                               and _sleeve_key(meta.get('sleeve_sizes')) ==
                               _sleeve_key(it.get('sleeve_sizes')))
                except (TypeError, ValueError):
                    meta_ok = False
            if (len(orders) == 1 and rem > 1e-9 and meta_ok
                    and abs(_original_size(orders[0]) - desired) <= 1e-9):
                continue
            if orders:
                to_cancel.extend(orders)
            if desired >= min_size - 1e-9:
                to_place.append((it, desired))
            continue
        if rem > desired + 1e-9:
            # A target size can SHRINK after a fill, an inventory increase, or a
            # shared event-cap reservation.  Leaving the old larger order
            # resting would make live exposure exceed the planner's cap.  The
            # exchange has no amend, so cancel and re-place the exact size.
            to_cancel.extend(by_key.get(k, []))
            if desired >= min_size - 1e-9:
                to_place.append((it, desired))
            continue
        if rem >= desired - 1e-9:
            continue
        deficit = desired - rem
        if deficit >= min_size - 1e-9:
            to_place.append((it, deficit))
        else:
            # Too small to top up; replace the shrunken remainder with a full
            # size order.  (Rare: only after a partial fill.)
            to_cancel.extend(by_key.get(k, []))
            to_place.append((it, desired))

    unidentified = [o for o in to_cancel
                    if not _g(o, 'id', 'order_id', default=None)]
    if unidentified:
        print('  placement skipped: an order to cancel has no id')
        _record_ambiguous_order_guard(
            ledger,
            {str(_g(o, 'asset_id', 'token_id', default='')) for o in to_cancel
             if _g(o, 'asset_id', 'token_id', default='')},
            cycle=cycle,
            order_ids=[_g(o, 'id', 'order_id', default=None)
                       for o in to_cancel
                       if _g(o, 'id', 'order_id', default=None)],
            state=state)
        return 0

    # De-duplicate cancellations by order id.
    seen_ids, cancel_ids = set(), []
    for o in to_cancel:
        oid = _g(o, 'id', 'order_id', default=None)
        if oid is not None and oid not in seen_ids:
            seen_ids.add(oid); cancel_ids.append(oid)
    cancel_failed = False
    ledger_error = False
    cancel_orders_by_id = {
        str(_g(order, 'id', 'order_id', default='')): order
        for order in to_cancel
        if _g(order, 'id', 'order_id', default=None)}
    if cancel_ids and owned_orders is not None:
        # The planning snapshot can age while merge/cash checks run.  Re-read
        # immediately before cancel so matched shares that appeared in between
        # are durably guarded instead of being replaced as if they were zero.
        try:
            fresh_rows = list(sdk_items_complete(client.list_open_orders()))
        except Exception as exc:
            print('  pre-cancel fresh listing failed:',
                  type(exc).__name__, str(exc)[:120])
            cancel_failed = True
            fresh_rows = None
        if fresh_rows is not None:
            fresh_by_id = {
                str(_g(row, 'id', 'order_id', default='')): row
                for row in fresh_rows
                if _g(row, 'id', 'order_id', default=None)}
            missing_ids = [order_id for order_id in cancel_ids
                           if order_id not in fresh_by_id]
            if missing_ids:
                missing_rows = []
                for order_id in missing_ids:
                    original = cancel_orders_by_id[order_id]
                    original_size = _g(original, 'original_size', 'size',
                                       default=0.0)
                    missing_rows.append(dict(
                        id=order_id,
                        asset_id=_text_value(_g(
                            original, 'asset_id', 'token_id', default='')),
                        condition_id=_text_value(_g(
                            original, 'condition_id', 'conditionId',
                            default='')),
                        size_matched=original_size))
                _record_partial_fill_guards(
                    ledger, state, missing_rows, cycle=cycle)
                partial_orders.extend(missing_rows)
                partial_block = True
                cancel_failed = True
            fresh_targets = [fresh_by_id[order_id] for order_id in cancel_ids
                             if order_id in fresh_by_id]
            fresh_partial = [
                order for order in fresh_targets
                if (_matched_size_strict(order) or 0.0) > 1e-9]
            if fresh_partial:
                _record_partial_fill_guards(
                    ledger, state, fresh_partial, cycle=cycle)
                partial_orders.extend(fresh_partial)
                partial_block = True
            cancel_ids = [str(_g(order, 'id', 'order_id'))
                          for order in fresh_targets]
    if cancel_ids:
        if ledger is not None:
            try:
                ledger.record_cancel_request(cancel_ids, cycle=cycle,
                                             reason='reconcile_stale')
            except Exception as exc:
                ledger_error = True
                print('  ledger cancel request failed; cancelling anyway:',
                      type(exc).__name__, str(exc)[:120])
        try:
            response = client.cancel_orders(order_ids=cancel_ids)
            n, fails = cancel_result(response, expected=cancel_ids)
            if ledger is not None:
                try:
                    canceled = _g(response, 'canceled', default=()) or ()
                    ledger.record_cancel_result(cancel_ids, canceled, fails,
                                                cycle=cycle)
                except Exception as exc:
                    ledger_error = True
                    print('  ledger cancel result failed:',
                          type(exc).__name__, str(exc)[:120])
            note = f"; {len(fails)} REFUSED ({list(fails.values())[:2]})" if fails else ""
            print(f"  cancelled {n}/{len(cancel_ids)} orders{note}")
            cancel_failed = (bool(fails) or n < len(cancel_ids)
                             or ledger_error)
        except Exception as e:
            print("  cancel error:", str(e)[:120])
            cancel_failed = True
        if cancel_ids and not cancel_failed:
            # The cancel response is not proof that the open-order view has
            # converged.  Re-list before placing anything; otherwise a stale
            # order plus a new one can exceed the target/cash cap.
            try:
                remaining = [o for o in sdk_items_complete(client.list_open_orders())
                             if str(_g(o, 'id', 'order_id', default=''))
                             in set(cancel_ids)]
            except Exception as exc:
                print('  cancel verification listing failed:',
                      type(exc).__name__, str(exc)[:120])
                cancel_failed = True
            else:
                if remaining:
                    print('  cancel not reflected in open orders;',
                          len(remaining), 'order(s) still visible')
                    cancel_failed = True
            if owned_orders is not None:
                get_order = getattr(client, 'get_order', None)
                final_partial = []
                for order_id in cancel_ids:
                    status_row = None
                    if callable(get_order):
                        try:
                            status_row = get_order(order_id=order_id)
                        except Exception as exc:
                            print('  post-cancel order status check failed:',
                                  type(exc).__name__, str(exc)[:120])
                    matched = (_matched_size_strict(status_row)
                               if status_row is not None else None)
                    if status_row is None or matched is None:
                        original = cancel_orders_by_id.get(order_id) or {}
                        matched = _g(original, 'original_size', 'size',
                                     default=0.0)
                    try:
                        matched = float(matched)
                    except (TypeError, ValueError, OverflowError):
                        matched = 0.0
                    if matched <= 1e-9:
                        continue
                    source = status_row if status_row is not None else original
                    final_partial.append(dict(
                        id=order_id,
                        asset_id=_text_value(_g(
                            source, 'asset_id', 'token_id', default='')),
                        condition_id=_text_value(_g(
                            source, 'condition_id', 'conditionId',
                            default='')),
                        size_matched=matched))
                if final_partial:
                    _record_partial_fill_guards(
                        ledger, state, final_partial, cycle=cycle)
                    partial_orders.extend(final_partial)
                    partial_block = True
    if cancel_failed:
        # Never place a new order while an old one may still be resting: that is
        # exactly how a desk can exceed its budget or shared event cap.  Leave
        # the target set unchanged and retry on the next cycle.
        _record_ambiguous_order_guard(
            ledger,
            {str(_g(o, 'asset_id', 'token_id', default='')) for o in to_cancel
             if _g(o, 'asset_id', 'token_id', default='')},
            cycle=cycle, order_ids=cancel_ids, state=state)
        print("  placement skipped: cancellation was not fully confirmed")
        return 0

    if partial_block:
        print("  placement skipped: partial-fill reconciliation is pending",
              flush=True)
        if ledger is not None:
            try:
                ledger.append(
                    'placement_skipped',
                    dict(reason='partial-fill reconciliation is pending',
                         orders=sorted({
                             str(_g(order, 'id', 'order_id', default=''))
                             for order in partial_orders
                             if _g(order, 'id', 'order_id', default=None)} |
                             active_partial_ids)),
                    cycle=cycle)
            except Exception as exc:
                print('  partial-fill guard ledger append failed:',
                      type(exc).__name__, str(exc)[:120])
        return 0

    placed = _place_order_intents(
        client, to_place, ledger=ledger, cycle=cycle, state=state)
    if quote_meta is not None:
        # Persist the target identity used by the sticky/partial-fill rule.
        quote_meta.clear()
        for it in intents:
            k = _order_key(it)
            quote_meta[_meta_key(k)] = dict(
                size=float(it['size']),
                sleeve_sizes=dict(it.get('sleeve_sizes') or {}))
    return placed


def run_cycle(client, live, st, do_merge=False, do_redeem=False):
    ctx = load_ctx()                       # books, tok, vol, tick, pys (once)
    if live:
        detected = detect_new_fills(
            client, st, advance=False, return_pending=True)
        fills, pending = detected if isinstance(detected, tuple) else (detected, [])
        protected = True
        # Cancel the opposite quote for pending matches too.  They are not
        # booked yet, but leaving the other leg resting during the finality
        # window is exactly how a stale completion becomes a naked pair.
        for t in list(fills) + list(pending):
            try:
                if cancel_opposite(client, ctx[1], t, st.get('tok_pairs')) == -1:
                    protected = False      # keep the cursor -> retry next cycle
            except Exception as e:
                protected = False
                print("  cancel_opposite raised:", type(e).__name__, str(e)[:120])
        if protected:
            commit_fill_cursor(st)
        else:
            st.pop('_pending_ts', None)
            st.pop('_pending_trade_keys', None)
    if live:
        scope = managed_tokens_from_state(st)
        inv = inventory_from_positions(
            fetch_positions(client, user=_funder(client), tokens=scope),
            tokens=scope)
    else:
        import shadow
        inv = shadow.load_state()['positions']
    quotes, tok = target_quotes(inv, ctx, st)
    inv_cost = sum(p['yes_cost'] + p['no_cost'] for p in inv.values())
    budget = max(0.0, float(CFG.get('max_exposure', 0.0)) - inv_cost)
    intents = intents_from(quotes, ctx[3], ladder=CFG.get('ladder', 0),
                           budget=budget)
    managed = set(scope) if live else set()
    managed |= {str(intent['token']) for intent in intents if intent.get('token')}
    # Also keep managing any token we quoted recently.  A market can drop out of
    # our universe on a volume/spread filter while STILL being tradeable, and its
    # resting orders must not be orphaned (they could fill on a book we no longer
    # track).  Persisted, bounded to the last few cycles' worth of tokens.
    managed |= {str(t) for t in (st.get('quoted_tokens') or [])}
    st['quoted_tokens'] = list(dict.fromkeys(managed))[-4000:]
    # Persist token -> opposite-token for everything we manage: a fill on a
    # market that has since dropped out of the universe must still be able to
    # find (and cancel) its opposite leg.
    pmap = dict(st.get('tok_pairs') or {})
    for _cond, _t in (tok or {}).items():
        if _cond == '_end' or not _t:
            continue
        a, b = str(_t[0]), str(_t[1])
        if a in managed and b in managed:
            pmap.setdefault(a, b)
            pmap.setdefault(b, a)
    st['tok_pairs'] = {k: v for k, v in pmap.items()
                       if k in managed or v in managed}
    st['tok_pairs'] = dict(list(st['tok_pairs'].items())[-4000:])
    print(f"[{time.strftime('%H:%M:%S')}] intents {len(intents)} over {len(quotes)} buckets "
          f"(inventory cost ${inv_cost:.0f}, order budget ${budget:.0f})")
    if not live and intents:
        # Dry runs used to print only a count, which hid the two things that
        # actually get an order rejected: an off-tick price and a sub-minimum
        # size.  Show a sample and count the violations.
        bad = [i for i in intents
               if i['price'] <= 0 or i['price'] >= 1
               or i['size'] < CFG.get('min_size', 5)
               or abs(round(i['price'] / i['tick']) * i['tick'] - i['price']) > 1e-6]
        print(f"  dry intents: yes {sum(1 for i in intents if i['leg'] == 'yes')}"
              f" / no {sum(1 for i in intents if i['leg'] == 'no')}"
              f"   off-grid|undersized|out-of-range: {len(bad)}")
        for i in intents[:5]:
            print(f"    {i['cond'][:10]}… {i['leg']:<3} px {i['price']:.3f} sz {i['size']:g}"
                  f" tick {i['tick']:g} token {str(i['token'])[:12]}…")
    if live:
        ambiguous_ok, ambiguous = resolve_ambiguous_order_guards(
            client, None, cycle=st.get('cycle'), state=st)
        if not ambiguous_ok:
            print('  placement skipped: ambiguous order cleanup not confirmed:',
                  len(ambiguous))
    placed = reconcile(client, intents, live, managed=managed, state=st)
    if do_merge:
        if live:
            merge_complete_sets(client, inv, cancel_first=True,
                                tokens=managed, state=st)
        else:
            try:
                wconds = mergeable_conditions(client)
            except Exception:
                wconds = None
            print_merge_plan(inv, conds=wconds)
    if do_redeem:
        redeem_resolved(client, dry=not live,
                        tokens=managed if live else None,
                        cancel_first=live, state=st)
    return intents


# ---------------------------------------------------------------- on-chain ops
def _mergeable_rows(client, user=None):
    user = user or _funder(client)
    return sdk_items_complete(client.list_positions(
        user=user, status='MERGEABLE', page_size=100))


def mergeable_conditions(client, user=None, tokens=None, rows=None):
    """Conditions with live complementary pairs, per the exchange's own view.

    `status='MERGEABLE'` is the SDK/data-api filter for "live complementary
    pairs the wallet can merge back to collateral" -- i.e. exactly the set a
    merge should target, without us having to trust local float inventory.
    """
    user = user or _funder(client)
    conds = []
    wanted = None if tokens is None else {str(token) for token in tokens if token}
    for p in (_mergeable_rows(client, user=user) if rows is None else rows):
        asset = _text_value(_g(p, 'asset_id', 'token_id', default=None))
        if wanted is not None and asset not in wanted:
            continue
        c = _g(p, 'condition_id', 'conditionId')
        if c:
            conds.append(str(c))
    return list(dict.fromkeys(conds))


def mergeable_inventory(client, user=None, tokens=None, rows=None):
    """Exact MERGEABLE wallet rows -> quote-engine inventory shape.

    ``merge_multiple_positions(amount='max')`` resolves the actual size from
    on-chain balances.  Local OPEN inventory can be one API refresh behind, so
    the ledger must prefer the exchange's MERGEABLE view for the amount and
    cost basis used in merge P&L.  Conditions missing a usable YES/NO row stay
    out of this map and are handled by the caller's local fallback.
    """
    user = user or _funder(client)
    wanted = None if tokens is None else {str(token) for token in tokens if token}
    out = {}
    for row in (_mergeable_rows(client, user=user) if rows is None else rows):
        cond = _g(row, 'condition_id', 'conditionId')
        asset = _text_value(_g(row, 'asset_id', 'token_id', default=None))
        outcome = str(_g(row, 'outcome', default='') or '').lower()
        if wanted is not None:
            if not asset:
                raise ValueError('mergeable position has no asset id')
            if asset not in wanted:
                continue
        missing = object()
        raw_size = _g(row, 'current_size', 'size', default=missing)
        raw_avg = _g(row, 'avg_price', 'avgPrice', default=missing)
        if raw_size is missing and raw_avg is missing:
            # Older fakes expose only a condition listing here.  It carries no
            # position fields and is handled by the caller's fallback path.
            continue
        if raw_size is missing or raw_size is None or raw_avg is missing or raw_avg is None:
            raise ValueError('mergeable position has incomplete size/cost')
        try:
            size = float(raw_size)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError('mergeable position has an invalid size') from exc
        if not math.isfinite(size) or size < 0:
            raise ValueError('mergeable position has an invalid size')
        if size <= 0:
            continue
        if not cond or outcome not in ('yes', 'no'):
            raise ValueError('mergeable position has no condition/outcome')
        try:
            avg = float(raw_avg)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError('mergeable position has an invalid cost') from exc
        if not math.isfinite(avg) or avg < 0:
            raise ValueError('mergeable position has an invalid cost')
        pos = out.setdefault(str(cond), dict(
            yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
        pos[outcome] += size
        pos[outcome + '_cost'] += size * avg
    return out


def cancel_orders_for_conditions(client, conditions, ledger=None, cycle=None,
                                 reason='condition_cancel', state=None):
    """Cancel resting orders on conditions that are about to be merged.

    A merge transaction can take seconds to confirm.  If an old completion
    quote stays on the book during that window, it can fill after the leg it
    was meant to complete has already been merged, leaving an unplanned naked
    position.  Cancel only orders whose ``condition_id`` is in the merge set;
    never touch unrelated/manual orders.

    Returns ``(n_canceled, confirmed)``.  Any unknown listing, missing order id,
    refused cancel, or short response is a failure; the caller must not merge
    while old orders may still be live.
    """
    want = {str(c).lower() for c in (conditions or ()) if c}
    if not want:
        return 0, True
    try:
        owned = _ledger_owned_orders(ledger)
    except Exception as exc:
        print('merge: order ownership is unknown:',
              type(exc).__name__, str(exc)[:120])
        return 0, False
    state_tokens = (managed_tokens_from_state(state)
                    if state is not None else set())
    try:
        open_orders = sdk_items_complete(client.list_open_orders())
    except Exception as e:
        print("merge: pre-merge open-order listing failed:",
              type(e).__name__, str(e)[:120])
        _record_ambiguous_order_guard(
            ledger, state_tokens, cycle=cycle, state=state)
        return 0, False
    orders = []
    external_without_id = False
    for o in open_orders:
        oid = _g(o, 'id', 'order_id', default=None)
        if owned is not None and oid and str(oid) not in owned:
            # Another actor's order in the shared wallet.  It is outside this
            # desk's cancellation scope even when the condition matches.
            continue
        cond = _g(o, 'condition_id', 'conditionId')
        if cond is None or not str(cond):
            if owned is not None and not oid:
                external_without_id = True
                continue
            print("merge: open order has no condition id; cannot prove it is "
                  "outside the merge set; NOT merging")
            asset = _text_value(_g(o, 'asset_id', 'token_id', default=''))
            _record_ambiguous_order_guard(
                ledger, state_tokens | ({asset} if asset else set()),
                cycle=cycle, state=state)
            return 0, False
        if str(cond).lower() in want:
            orders.append(o)
    if external_without_id:
        print("merge: an unowned order without an id may belong to this desk; "
              "cancellation cannot be proven")
        _record_ambiguous_order_guard(
            ledger, state_tokens, cycle=cycle, state=state)
        return 0, False
    if owned is not None:
        expected_ids = {
            order_id for order_id, meta in owned.items()
            if str(meta.get('condition_id') or '').lower() in want}
        visible_ids = {
            str(_g(o, 'id', 'order_id', default=''))
            for o in open_orders
            if _g(o, 'id', 'order_id', default=None)}
        missing = expected_ids - visible_ids
        if missing:
            print("merge: an owned order in the merge set is not visible; "
                  "cancellation cannot be confirmed")
            _record_ambiguous_order_guard(
                ledger, state_tokens, cycle=cycle,
                order_ids=sorted(missing), state=state)
            return 0, False
        if not orders:
            print("merge: no strategy-owned orders remain on the merge set")
            return 0, True
    if not orders:
        print("merge: open-order listing is empty; cancellation cannot be "
              "confirmed")
        _record_ambiguous_order_guard(
            ledger, state_tokens, cycle=cycle, state=state)
        return 0, False
    guard_tokens = state_tokens | {
        str(_g(o, 'asset_id', 'token_id', default='')) for o in orders
        if _g(o, 'asset_id', 'token_id', default='')}
    order_ids = []
    for o in orders:
        oid = _g(o, 'id', 'order_id')
        if not oid:
            print("merge: pre-merge cancel has an order without id; NOT merging")
            _record_ambiguous_order_guard(
                ledger, guard_tokens, cycle=cycle, state=state)
            return 0, False
        order_ids.append(str(oid))
    ledger_ok = True
    try:
        if ledger is not None:
            try:
                ledger.record_cancel_request(order_ids, cycle=cycle,
                                             reason=reason)
            except Exception as ledger_exc:
                ledger_ok = False
                print(f'{reason}: ledger cancel request failed:',
                      type(ledger_exc).__name__, str(ledger_exc)[:120])
        response = client.cancel_orders(order_ids=order_ids)
        n, fails = cancel_result(response, expected=order_ids)
        if ledger is not None:
            try:
                canceled = _g(response, 'canceled', default=()) or ()
                ledger.record_cancel_result(order_ids, canceled, fails,
                                            cycle=cycle)
            except Exception as ledger_exc:
                ledger_ok = False
                print(f'{reason}: ledger cancel result failed:',
                      type(ledger_exc).__name__, str(ledger_exc)[:120])
    except Exception as e:
        print("merge: pre-merge cancel error:", type(e).__name__, str(e)[:120])
        _record_ambiguous_order_guard(
            ledger, guard_tokens, cycle=cycle, order_ids=order_ids, state=state)
        return 0, False
    if fails or n < len(order_ids):
        print(f"merge: pre-merge cancel not confirmed ({n}/{len(order_ids)}; "
              f"{list(fails.values())[:2]}); NOT merging")
        _record_ambiguous_order_guard(
            ledger, guard_tokens, cycle=cycle, order_ids=order_ids, state=state)
        return n, False
    try:
        remaining = [o for o in sdk_items_complete(client.list_open_orders())
                     if str(_g(o, 'id', 'order_id', default=''))
                     in set(order_ids)]
    except Exception as e:
        print("merge: pre-merge cancel verification failed:",
              type(e).__name__, str(e)[:120])
        _record_ambiguous_order_guard(
            ledger, guard_tokens, cycle=cycle, order_ids=order_ids, state=state)
        return n, False
    if remaining:
        print(f"merge: pre-merge cancel not reflected in open orders "
              f"({len(remaining)} still visible); NOT merging")
        _record_ambiguous_order_guard(
            ledger, guard_tokens, cycle=cycle, order_ids=order_ids, state=state)
        return n, False
    if not ledger_ok:
        print(f'{reason}: cancel confirmed but ledger evidence is incomplete; '
              'blocking the dependent on-chain operation')
        _record_ambiguous_order_guard(
            ledger, guard_tokens, cycle=cycle, order_ids=order_ids, state=state)
        return n, False
    print(f"merge: cancelled {n} resting order(s) on {len(want)} condition(s)")
    return n, True


def cancel_open_orders_for_tokens(client, tokens, ledger=None, cycle=None,
                                  reason='token_cancel', state=None):
    """Cancel only resting orders whose asset is in this desk's token scope."""
    wanted = {str(token) for token in (tokens or ()) if token}
    if not wanted:
        return 0, True
    try:
        owned = _ledger_owned_orders(ledger)
    except Exception as exc:
        print(f'{reason}: order ownership is unknown:',
              type(exc).__name__, str(exc)[:120])
        return 0, False
    try:
        open_orders = sdk_items_complete(client.list_open_orders())
    except Exception as exc:
        print(f'{reason}: open-order listing failed:',
              type(exc).__name__, str(exc)[:120])
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, state=state)
        return 0, False
    if not open_orders:
        print(f'{reason}: open-order listing is empty; cancellation cannot be '
              'confirmed')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, state=state)
        return 0, False
    order_ids = []
    missing_id = False
    for order in open_orders:
        asset = _text_value(_g(order, 'asset_id', 'token_id', default=None))
        if asset not in wanted:
            continue
        oid = _g(order, 'id', 'order_id')
        if owned is not None and oid and str(oid) not in owned:
            continue
        if not oid:
            missing_id = True
            continue
        order_ids.append(str(oid))
    if missing_id:
        print(f'{reason}: managed order has no id; cannot prove cancel')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, state=state)
        return 0, False
    if owned is not None:
        expected_ids = {
            order_id for order_id, meta in owned.items()
            if meta.get('asset_id') in wanted}
        visible_ids = {
            str(_g(order, 'id', 'order_id', default=''))
            for order in open_orders
            if _g(order, 'id', 'order_id', default=None)}
        missing = expected_ids - visible_ids
        if missing:
            print(f'{reason}: an owned order in scope is not visible; '
                  'cancellation cannot be confirmed')
            _record_ambiguous_order_guard(
                ledger, wanted, cycle=cycle, order_ids=sorted(missing),
                state=state)
            return 0, False
        if not order_ids:
            print(f'{reason}: no strategy-owned orders remain in scope')
            return 0, True
    if not order_ids:
        print(f'{reason}: open-order listing is empty; cancellation cannot be '
              'confirmed')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, state=state)
        return 0, False
    ledger_ok = True
    if ledger is not None:
        try:
            ledger.record_cancel_request(order_ids, cycle=cycle, reason=reason)
        except Exception as exc:
            ledger_ok = False
            print(f'{reason}: ledger cancel request failed; cancelling anyway:',
                  type(exc).__name__, str(exc)[:120])
    try:
        response = client.cancel_orders(order_ids=order_ids)
    except Exception as exc:
        print(f'{reason}: cancel error:', type(exc).__name__, str(exc)[:120])
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=order_ids, state=state)
        return 0, False
    n, fails = cancel_result(response, expected=order_ids)
    if ledger is not None:
        try:
            canceled = _g(response, 'canceled', default=()) or ()
            ledger.record_cancel_result(order_ids, canceled, fails, cycle=cycle)
        except Exception as exc:
            ledger_ok = False
            print(f'{reason}: ledger cancel result failed:',
                  type(exc).__name__, str(exc)[:120])
    if fails or n < len(order_ids):
        print(f'{reason}: cancel not confirmed ({n}/{len(order_ids)}; '
              f'{list(fails.values())[:2]})')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=order_ids, state=state)
        return n, False
    try:
        wanted_ids = set(order_ids)
        remaining = [o for o in sdk_items_complete(client.list_open_orders())
                     if str(_g(o, 'id', 'order_id', default='')) in wanted_ids]
    except Exception as exc:
        print(f'{reason}: cancel verification failed:',
              type(exc).__name__, str(exc)[:120])
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=order_ids, state=state)
        return n, False
    if remaining:
        print(f'{reason}: cancel not reflected in open orders; '
              f'{len(remaining)} still visible')
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=order_ids, state=state)
        return n, False
    if not ledger_ok:
        _record_ambiguous_order_guard(
            ledger, wanted, cycle=cycle, order_ids=order_ids, state=state)
        return n, False
    return n, ledger_ok


def _tx_hash(value):
    return _g(value, 'transaction_hash', 'tx_hash', default=None)


def _activity_amount_for_tx(client, activity_type, tx, condition_id=None):
    """Return the wallet-reported pUSD amount for one confirmed tx, if visible."""
    if client is None or not tx:
        return None
    try:
        kwargs = dict(activity_types=(activity_type,), page_size=100)
        if condition_id:
            kwargs['condition_id'] = condition_id
        rows = sdk_items_complete(client.list_activity(**kwargs))
    except Exception:
        return None
    for row in rows:
        row_tx = _text_value(_g(row, 'transaction_hash', 'tx_hash', default=None))
        if row_tx != str(tx):
            continue
        amount = _num(_g(row, 'amount', 'usdc_size', default=0.0))
        return amount if amount > 0 else None
    return None


def _is_terminal_tx_error(exc):
    """True only for the SDK's terminal on-chain transaction failure."""
    try:
        from polymarket.errors import TransactionFailedError
    except ImportError:
        return False
    return isinstance(exc, TransactionFailedError)


def _is_ambiguous_tx_error(exc):
    """Whether an exception may conceal an already-submitted transaction."""
    try:
        from polymarket.errors import (
            AutoCancelDailyLimitError, CancelledSigningError,
            ConnectionLostError, InsufficientAllowanceError,
            InsufficientLiquidityError, RateLimitError, RequestRejectedError,
            SigningError, TimeoutError as SdkTimeoutError, TransportError,
            TransactionFailedError, UnexpectedResponseError, UserInputError,
        )
    except ImportError:
        # An unknown SDK may have submitted the transaction before raising.
        # Without its exception taxonomy there is no safe basis for retrying.
        return True
    if isinstance(exc, (TransportError, ConnectionLostError,
                        UnexpectedResponseError, SdkTimeoutError,
                        TimeoutError, OSError)):
        return True
    if isinstance(exc, TransactionFailedError):
        # A terminal on-chain revert is handled separately and will not appear
        # in activity.
        return False
    if isinstance(exc, (UserInputError, SigningError, CancelledSigningError,
                        InsufficientAllowanceError,
                        InsufficientLiquidityError, RateLimitError,
                        AutoCancelDailyLimitError)):
        # These are rejected before a transaction can be broadcast.
        return False
    if isinstance(exc, RequestRejectedError):
        status = int(getattr(exc, 'status', 0) or 0)
        return status in (408, 409) or status >= 500
    # Never guess that an unclassified exception happened before submission.
    # A false "failed" record permits a retry and can double a merge/redeem.
    return True


def _record_tx_pre_submit(ledger, kind, condition_id, amount, cycle, extra=None):
    """Persist an unknown-outcome marker before an on-chain submission.

    The SDK call can return a handle and then the process can die before the
    submitted event is written.  A pre-submit pending event makes that crash
    block retries until wallet activity or a terminal failure resolves it.
    """
    operation_id = uuid.uuid4().hex
    if ledger is None:
        return operation_id
    try:
        ledger.record_transaction(
            kind + '_pending', condition_id=condition_id, amount=amount,
            cycle=cycle, error='submission started; outcome not yet recorded',
            extra=dict(extra or {}, pre_submit=True,
                       operation_id=operation_id))
        return operation_id
    except Exception as exc:
        print(f'  {kind} pre-submit ledger write failed:',
              type(exc).__name__, str(exc)[:120])
        return False


def _record_tx_submission_error(ledger, kind, condition_id, amount, exc,
                                cycle, extra=None):
    """Record a terminal tx-submit failure or an unknown-outcome submission."""
    ambiguous = _is_ambiguous_tx_error(exc)
    state = 'pending' if ambiguous else 'failed'
    if ledger is not None:
        try:
            ledger.record_transaction(
                kind + '_' + state, condition_id=condition_id, amount=amount,
                cycle=cycle, error=f'{type(exc).__name__}: {exc}',
                extra=dict(extra or {}, submission_ambiguous=ambiguous,
                           submission_error=type(exc).__name__))
        except Exception as ledger_exc:
            # The exchange outcome, not the ledger, determines whether a retry
            # is safe.  Callers still run exchange cleanup and persist a guard.
            print('  tx submission-error ledger write failed:',
                  type(ledger_exc).__name__, str(ledger_exc)[:120])
    return ambiguous


def _record_tx_event(ledger, kind, condition_id, handle, cycle, amount=None,
                     extra=None, client=None):
    """Record submitted and (when available) confirmed transaction evidence."""
    submitted = _tx_hash(handle)
    if ledger is not None:
        ledger.record_transaction(
            kind + '_submitted', condition_id=condition_id,
            tx_hash=submitted, amount=amount, cycle=cycle,
            extra=dict(extra or {}, handle=repr(handle)))
    wait = getattr(handle, 'wait', None)
    if not callable(wait):
        if ledger is not None:
            ledger.record_transaction(
                kind + '_pending', condition_id=condition_id,
                tx_hash=submitted, amount=amount, cycle=cycle,
                error='transaction handle cannot be awaited',
                extra=extra)
        print(f'{kind} pending {str(condition_id)[:14]}: '
              'transaction handle has no wait()')
        return submitted, False
    try:
        outcome = wait()
    except Exception as exc:
        # A timeout is genuinely unknown and must stay pending.  A terminal
        # on-chain revert is different: it will never appear in wallet activity,
        # so recording it as pending would block the desk forever.  Record the
        # terminal failure and let the next cycle retry from fresh balances.
        terminal = _is_terminal_tx_error(exc)
        state = 'failed' if terminal else 'pending'
        if ledger is not None:
            ledger.record_transaction(
                kind + '_' + state, condition_id=condition_id,
                tx_hash=submitted, amount=amount, cycle=cycle,
                error=f'{type(exc).__name__}: {exc}', extra=extra)
        print(f'{kind} {state} {str(condition_id)[:14]}:',
              type(exc).__name__, str(exc)[:140])
        return submitted, False
    confirmed = _tx_hash(outcome) or submitted
    if not confirmed:
        if ledger is not None:
            ledger.record_transaction(
                kind + '_pending', condition_id=condition_id,
                tx_hash=submitted, amount=amount, cycle=cycle,
                error='terminal outcome has no transaction hash',
                extra=extra)
        print(f'{kind} pending {str(condition_id)[:14]}: '
              'terminal outcome has no transaction hash')
        return submitted, False
    event_amount = amount
    event_extra = dict(extra or {})
    actual = _activity_amount_for_tx(
        client, kind.upper(), confirmed, condition_id=condition_id)
    if actual is not None:
        event_amount = actual
        event_extra['actual_amount'] = actual
        event_extra['amount_source'] = 'wallet_activity'
        if kind == 'merge':
            try:
                event_extra['actual_pnl'] = actual * (
                    1.0 - float(event_extra['yes_avg'])
                    - float(event_extra['no_avg']))
                event_extra['actual_pnl_basis'] = 'wallet_mergeable_avg'
            except (KeyError, TypeError, ValueError):
                pass
    if ledger is not None:
        ledger.record_transaction(
            kind + '_confirmed', condition_id=condition_id,
            tx_hash=confirmed, amount=event_amount, cycle=cycle,
            extra=event_extra)
    return confirmed, True


def merge_complete_sets(client, inv=None, cancel_first=False, ledger=None,
                        cycle=None, tokens=None, state=None):
    """Merge complementary pairs (1 Yes + 1 No -> collateral) via the SDK.

    The SDK resolves the right path per market (weather markets are neg-risk, so
    positions are wcol-collateralised and must go through the NegRiskAdapter).
    Payout is pUSD, so the returned collateral is immediately usable for new
    BUY orders.  The live cash guard still re-reads the on-chain pUSD balance
    every cycle because settlement/finality can lag the CLOB fill.

    Two live-only hazards this avoids:
      * amounts are `"max"`, resolved by the SDK from ON-CHAIN ERC-1155 balances.
        A stale local inventory can therefore never produce the
        "Requested merge amount ... exceeds the maximum mergeable amount" error.
      * one call per condition, so a single reverting condition cannot sink the
        whole batch (the batch API builds ONE relayer tx from all calls).
    """
    cands = []
    mergeable_inv = {}
    mergeable_rows = None
    try:
        mergeable_rows = _mergeable_rows(client, user=_funder(client))
        mergeable_inv = mergeable_inventory(
            client, tokens=tokens, rows=mergeable_rows)
        cands = [cond for cond, pos in mergeable_inv.items()
                 if min(float(pos.get('yes') or 0),
                        float(pos.get('no') or 0)) > 0]
    except ValueError as e:
        print("merge: MERGEABLE inventory is unsafe:",
              type(e).__name__, str(e)[:120])
        return 0
    except Exception as e:
        print("merge: MERGEABLE inventory failed:", type(e).__name__, str(e)[:120])
    if not cands:
        # Fakes/older clients may expose only the condition listing.  Keep the
        # existing wallet-view path, with local inventory supplying cost basis.
        try:
            cands = mergeable_conditions(
                client, tokens=tokens, rows=mergeable_rows)
        except Exception as e:
            print("merge: MERGEABLE listing failed:", type(e).__name__, str(e)[:120])
    if mergeable_inv:
        cands = [cond for cond in cands
                 if cond not in mergeable_inv
                 or min(float(mergeable_inv[cond].get('yes') or 0),
                        float(mergeable_inv[cond].get('no') or 0)) > 0]
    for cond, pos in (inv or {}).items():
        if not str(cond).startswith('0x'):
            continue
        try:
            m = min(float(pos.get('yes') or 0), float(pos.get('no') or 0))
        except (TypeError, ValueError):
            m = 0.0
        if m >= 0.5 and str(cond) not in cands:
            cands.append(str(cond))
    if not cands:
        print("merge: nothing to merge")
        return 0
    pending_read_failed = False
    if ledger is not None:
        try:
            pending_tx = live_ledger.pending_transactions(ledger)
        except Exception as exc:
            print('merge: pending transaction read failed:',
                  type(exc).__name__, str(exc)[:120])
            pending_tx = []
            pending_read_failed = True
        if any(item.get('kind') in ('merge', 'redeem') for item in pending_tx):
            print('merge: an earlier merge/redeem is still unconfirmed; '
                  'blocking a new chain submission')
            return 0
    if cancel_first:
        _n_cancelled, confirmed = cancel_orders_for_conditions(
            client, cands, ledger=ledger, cycle=cycle, reason='pre_merge',
            state=state)
        if not confirmed:
            print("merge: pre-merge cancellation was not confirmed; retry next cycle")
            if ledger is not None:
                ledger.record_transaction(
                    'merge_precancel_failed', cycle=cycle,
                    error='pre-merge cancellation not confirmed',
                    extra=dict(conditions=cands))
            return 0
    if pending_read_failed:
        print('merge: pending transaction state is unknown; blocking the '
              'chain submission after protective cancellation')
        return 0
    n = 0
    pending_cond = None
    for cond in cands:
        expected = None
        merge_meta = {}
        try:
            pos = (mergeable_inv.get(cond)
                   or (inv or {}).get(cond) or {})
            expected = min(float(pos.get('yes') or 0),
                           float(pos.get('no') or 0))
            yes_size = float(pos.get('yes') or 0)
            no_size = float(pos.get('no') or 0)
            if expected is not None and yes_size > 0 and no_size > 0:
                yes_avg = float(pos.get('yes_cost') or 0) / yes_size
                no_avg = float(pos.get('no_cost') or 0) / no_size
                merge_meta = dict(
                    expected_amount=expected, yes_avg=yes_avg, no_avg=no_avg,
                    expected_pnl=expected * (1.0 - yes_avg - no_avg))
        except (TypeError, ValueError):
            expected = None
        if ledger is not None:
            ledger.record_transaction('merge_intent', condition_id=cond,
                                      amount=expected, cycle=cycle)
        operation_id = _record_tx_pre_submit(
            ledger, 'merge', cond, expected, cycle, extra=merge_meta)
        if not operation_id:
            return 0
        tx_meta = dict(merge_meta, operation_id=operation_id)
        try:
            h = client.merge_multiple_positions(
                positions=[{"condition_id": cond, "amount": "max"}])
            print(f"merge {cond[:14]} -> tx {getattr(h, 'transaction_hash', h)}")
            _tx, confirmed = _record_tx_event(
                ledger, 'merge', cond, h, cycle, expected, extra=tx_meta,
                client=client)
            if not confirmed:
                pending_cond = cond
                break
            n += 1
        except Exception as e:
            print(f"merge error {cond[:14]}:", type(e).__name__, str(e)[:160])
            if _record_tx_submission_error(
                    ledger, 'merge', cond, expected, e, cycle,
                    extra=tx_meta):
                pending_cond = cond
                break
    if pending_cond is not None:
        raise RuntimeError(
            f'merge submitted but not confirmed for {pending_cond}; '
            'blocking new placement until chain finality')
    return n


def print_merge_plan(inv, conds=None):
    """Dry-run: show which conditions WOULD be merged (sends nothing).

    `conds` = the exchange's MERGEABLE listing for the real wallet, when a
    funder is known; otherwise fall back to local (shadow) inventory so the
    rehearsal still prints something meaningful offline.
    """
    if conds is not None:
        if not conds:
            print("merge plan (dry): wallet view says nothing mergeable")
            return
        print(f"merge plan (dry): {len(conds)} wallet conditions would merge "
              f"(amount='max', chain-resolved)")
        for cond in conds[:8]:
            print(f"  {cond[:14]}")
        return
    plan = []
    for cond, pos in (inv or {}).items():
        if not str(cond).startswith('0x'):
            continue
        try:
            m = min(float(pos.get('yes') or 0), float(pos.get('no') or 0))
        except (TypeError, ValueError):
            continue
        if m >= 0.5:
            plan.append((cond, m))
    if not plan:
        print("merge plan (dry): nothing mergeable in local inventory")
        return
    tot = sum(m for _, m in plan)
    print(f"merge plan (dry): {len(plan)} conditions, {tot:.2f} sets -> "
          f"~${tot:.2f} collateral (amount would be 'max', chain-resolved)")
    for cond, m in plan[:8]:
        print(f"  {cond[:14]}  {m:.2f} sets")


def _settlement_rows(client, user):
    """Raw REDEEMABLE_LOST/REDEEMABLE rows with their filter status."""
    rows = []
    # The data API's REDEEMABLE_LOST value is a FILTER, not the row status:
    # a zero-payout position still reports status=REDEEMABLE.  Query the lost
    # filter first so an overlapping row can never be booked at 1.0/share.
    for status in ('REDEEMABLE_LOST', 'REDEEMABLE'):
        try:
            rows.extend((row, status) for row in sdk_items_complete(
                client.list_positions(user=user, status=status, page_size=100)))
        except Exception as exc:
            raise RuntimeError(
                f'{status} position listing failed: '
                f'{type(exc).__name__}: {exc}') from exc
    return rows


def fetch_settlement_positions(client, user=None):
    """Return all resolved positions that still need settlement/redeem."""
    user = user or _funder(client)
    return [row for row, _status in _settlement_rows(client, user)]


def _settlement_groups(client, user, tokens=None):
    """Final redeemable/lost positions grouped by condition."""
    rows = _settlement_rows(client, user)
    groups = {}
    wanted = None if tokens is None else {str(token) for token in tokens if token}
    seen = set()
    lost_keys = set()
    for row, status in rows:
        if status != 'REDEEMABLE_LOST':
            continue
        cond = _g(row, 'condition_id', 'conditionId')
        asset = _text_value(_g(row, 'asset_id', 'token_id', default=None))
        lost_keys.add(('asset', asset) if asset else (
            'cond_outcome', str(cond or '').lower(),
            _text_value(_g(row, 'outcome', default='')).lower()))
    for row, status in rows:
        cond = _g(row, 'condition_id', 'conditionId')
        asset = _text_value(_g(row, 'asset_id', 'token_id', default=None))
        if not cond:
            continue
        if wanted is not None and asset not in wanted:
            continue
        key = ('asset', asset) if asset else (
            'cond_outcome', str(cond).lower(),
            _text_value(_g(row, 'outcome', default='')).lower())
        if status == 'REDEEMABLE' and key in lost_keys:
            continue
        identity = (str(cond).lower(), asset or (
            _text_value(_g(row, 'outcome', default='')),
            _num(_g(row, 'current_size', 'size', default=0.0)),
            _num(_g(row, 'avg_price', 'avgPrice', default=0.0)),
            _num(_g(row, 'current_value', default=0.0))))
        if identity in seen:
            continue
        seen.add(identity)
        size = _num(_g(row, 'current_size', 'size', default=0.0))
        # REDEEMABLE means the held outcome pays exactly 1/share; LOST pays 0.
        # Do not use a market mark/current_value for final cash accounting.
        value = size if status == 'REDEEMABLE' else 0.0
        cost = _position_cost(row, size)
        if cost is None:
            raise ValueError(
                f'settlement cost is unknown for {cond} {asset or ""}')
        group = groups.setdefault(str(cond), dict(condition_id=str(cond),
                                                  rows=[], cost=0.0,
                                                  payout=0.0,
                                                  row_accounting=[]))
        group['rows'].append(row)
        group['cost'] += cost
        group['payout'] += value
        group['row_accounting'].append(dict(
            asset_id=asset or None, condition_id=str(cond),
            outcome=_text_value(_g(row, 'outcome', default='')).lower() or None,
            size=size, cost=cost, payout=value))
    return groups


def _position_cost(row, size):
    """Cost basis; unknown cost is ``None``, never an inferred zero.

    ``total_cost_usdc``/``entry_cost_usdc`` are authoritative when positive.
    A zero total can be a missing-field sentinel, so fall back to the reported
    average price.  If no usable cost or average exists, callers must fail
    closed rather than treating the position as free.
    """
    for field in ('total_cost_usdc', 'entry_cost_usdc'):
        raw = _g(row, field, default=None)
        try:
            cost = float(raw)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(cost) and cost > 0:
            return cost
    raw_avg = _g(row, 'avg_price', 'avgPrice', default=None)
    try:
        avg = float(raw_avg)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(avg) or avg < 0:
        return None
    try:
        shares = float(size)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(shares) or shares < 0:
        return None
    return shares * avg


def record_live_settlements(client, ledger, user=None, cycle=None, tokens=None):
    """Book final 0/1 settlement P&L from wallet positions before redeem."""
    if ledger is None:
        return {}
    user = user or _funder(client)
    groups = _settlement_groups(client, user, tokens=tokens)
    _record_settlement_groups(ledger, groups, cycle=cycle)
    return groups


def _record_settlement_groups(ledger, groups, cycle=None):
    """Append cumulative per-leg settlement revisions for each condition.

    A winning leg disappears from the position listing after redemption.  The
    residual losing leg must not replace the complete final settlement with a
    smaller cost/payout snapshot.  New leg identities are merged into the
    prior accounting; a leg that disappears is retained.  A later snapshot is
    skipped only when its merged leg set is unchanged.
    """
    if ledger is None:
        return
    import live_ledger
    previous = {}
    for event in ledger.events('settlement'):
        data = event.get('data') or {}
        cond = data.get('condition_id')
        if cond:
            previous[str(cond)] = event
    for cond, group in (groups or {}).items():
        prev = previous.get(str(cond))
        if prev:
            data = prev.get('data') or {}
            prior_rows = {
                live_ledger.settlement_row_key(row): dict(row)
                for row in (data.get('row_accounting') or ())
                if isinstance(row, dict)
            }
            if prior_rows:
                merged = dict(prior_rows)
                for row in (group.get('row_accounting') or ()):
                    if isinstance(row, dict):
                        merged[live_ledger.settlement_row_key(row)] = dict(row)
                if merged == prior_rows:
                    continue
                cost = sum(_num(row.get('cost')) for row in merged.values())
                payout = sum(_num(row.get('payout')) for row in merged.values())
                ledger.record_settlement(
                    cond, cost, payout, group['rows'], cycle=cycle,
                    row_accounting=list(merged.values()))
                continue
            # Legacy events did not store per-leg accounting.  Preserve the
            # old monotonic rule for those ledgers: a smaller residual snapshot
            # must not replace a complete final settlement.
            if (group['cost'] <= _num(data.get('cost')) + 1e-9
                    and group['payout'] <= _num(data.get('payout')) + 1e-9):
                continue
        ledger.record_settlement(
            cond, group['cost'], group['payout'], group['rows'], cycle=cycle,
            row_accounting=group.get('row_accounting'))


def _redeem_event_state(ledger):
    """Latest ledger positions for each condition's redeem lifecycle.

    Event order is authoritative: a settlement recorded after a prior redeem
    means a new residual leg became visible and must be redeemed again.  A
    confirmed redeem after the latest settlement means that condition is done
    until another settlement revision arrives.
    """
    state = {}
    if ledger is None:
        return state
    for idx, event in enumerate(ledger.events()):
        kind = event.get('kind')
        data = event.get('data') or {}
        cond = data.get('condition_id')
        if not cond:
            continue
        key = str(cond).lower()
        row = state.setdefault(key, {})
        if kind in ('settlement', 'redeem_confirmed', 'redeem_failed',
                    'redeem_submitted', 'redeem_pending'):
            row[kind] = idx
    return state


def _redeem_needs_attempt(cond, event_state, pending_conditions):
    """Whether a still-held resolved condition needs a redeem submission."""
    key = str(cond).lower()
    if key in pending_conditions:
        return False
    state = event_state.get(key) or {}
    confirmed = state.get('redeem_confirmed')
    settlement = state.get('settlement', -1)
    if confirmed is not None and confirmed > settlement:
        return False
    return True


def redeem_resolved(client, user=None, dry=False, ledger=None, cycle=None,
                    tokens=None, groups=None, cancel_first=False, state=None):
    """Redeem every resolved position, including zero-payout losing legs.

    The CTF redeem call burns both outcome tokens for a condition.  A lost leg
    still has a zero payout, but leaving it unredeemed leaves a ghost position
    in the wallet and makes live inventory diverge from paper.  The data API's
    ``REDEEMABLE_LOST`` filter is therefore part of the same due set as
    ``REDEEMABLE``.

    `dry=True` only PRINTS the plan (works with a read-only PublicClient).
    With ``cancel_first=True`` the live executor cancels and verifies every
    resting order on a condition before burning its resolved positions.  A
    merge already does this; redeem needs the same protection against a stale
    quote filling while the position is being burned.
    """
    user = user or _funder(client)
    if not user:
        print("redeem plan (dry): set POLY_FUNDER to rehearse against your wallet"
              if dry else "redeem: no wallet known (set POLY_FUNDER)")
        return 0
    if groups is None:
        try:
            groups = _settlement_groups(client, user, tokens=tokens)
        except Exception as e:
            print("redeem: listing failed:", type(e).__name__, str(e)[:140])
            return 0
    if ledger is not None:
        _record_settlement_groups(ledger, groups, cycle=cycle)
    event_state = _redeem_event_state(ledger)
    pending_conditions = set()
    pending_all = []
    if ledger is not None:
        import live_ledger
        pending_all = live_ledger.pending_transactions(ledger)
        pending_conditions = {
            str(item.get('condition_id')).lower()
            for item in pending_all
            if item.get('condition_id')
        }
    if any(item.get('kind') in ('merge', 'redeem') for item in pending_all):
        print('redeem: an earlier merge/redeem is still unconfirmed; '
              'blocking a new chain submission')
        return 0
    due = [(str(cond), group['payout'], group)
           for cond, group in groups.items()
           if _redeem_needs_attempt(cond, event_state, pending_conditions)]
    due.sort(key=lambda row: (-float(row[1]), row[0]))
    if not due:
        print("redeem: nothing redeemable")
        return 0
    if dry:
        tot = sum(v for _, v, _group in due)
        lost = sum(1 for _, v, _group in due if float(v) <= 0.05)
        print(f"redeem plan (dry): {len(due)} resolved conditions, "
              f"~${tot:.2f} winning payout, {lost} zero-payout")
        for cond, v, _group in due[:8]:
            print(f"  {cond[:14]}  ${v:.2f}")
        return 0
    if cancel_first:
        due_conditions = [cond for cond, _v, _group in due]
        _n, confirmed = cancel_orders_for_conditions(
            client, due_conditions, ledger=ledger, cycle=cycle,
            reason='pre_redeem', state=state)
        if not confirmed:
            print('redeem: pre-redeem cancellation was not confirmed; '
                  'NOT redeeming this cycle')
            if ledger is not None:
                ledger.record_transaction(
                    'redeem_precancel_failed', cycle=cycle,
                    error='pre-redeem cancellation not confirmed',
                    extra=dict(conditions=due_conditions))
            return 0
    n = 0
    ambiguous_cond = None
    for cond, _v, _group in due:
        if ledger is not None:
            ledger.record_transaction('redeem_intent', condition_id=cond,
                                      amount=_v, cycle=cycle)
        operation_id = _record_tx_pre_submit(
            ledger, 'redeem', cond, _v, cycle)
        if not operation_id:
            return 0
        tx_meta = dict(operation_id=operation_id)
        try:
            h = client.redeem_positions(condition_id=cond)
            print(f"redeem {cond[:14]} -> tx {getattr(h, 'transaction_hash', h)}")
            _tx, confirmed = _record_tx_event(
                ledger, 'redeem', cond, h, cycle, _v, extra=tx_meta,
                client=client)
            if not confirmed:
                ambiguous_cond = cond
                break
            n += 1
        except Exception as e:
            print(f"redeem error {cond[:14]}:", type(e).__name__, str(e)[:160])
            if _record_tx_submission_error(
                    ledger, 'redeem', cond, _v, e, cycle, extra=tx_meta):
                ambiguous_cond = cond
                break
    if ambiguous_cond is not None:
        raise RuntimeError(
            f'redeem submission outcome is unknown for {ambiguous_cond}; '
            'blocking new placement until wallet activity resolves it')
    return n


def _position_token(row):
    return _text_value(_g(row, 'asset_id', 'token_id', 'token', default=None))


def _text_value(value):
    return '' if value is None else str(value)


def _position_condition(row):
    return _text_value(_g(row, 'condition_id', 'conditionId', 'market',
                          default=None))


def _best_bid(book):
    levels = getattr(book, 'bids', None)
    if levels is None and isinstance(book, dict):
        levels = book.get('bids')
    best = None
    for level in levels or ():
        try:
            price = float(_g(level, 'price', default=0.0))
        except (TypeError, ValueError):
            continue
        if best is None or price > best:
            best = price
    return best


def _sell_shares(size, places=2):
    """Floor a SELL size to the CLOB's share precision (never oversell)."""
    try:
        quantum = Decimal(1).scaleb(-int(places))
        return float(Decimal(str(size)).quantize(quantum,
                                                 rounding=ROUND_DOWN))
    except Exception:
        return 0.0


def _sell_floor(best_bid, slippage, tick, min_price=None):
    """On-grid SELL minimum price, conservative for explicit min_price."""
    try:
        tick_d = Decimal(str(tick))
        raw = max(Decimal(str(tick)),
                  Decimal(str(best_bid)) - Decimal(str(max(0.0, slippage))))
        if min_price is not None:
            raw = max(raw, Decimal(str(min_price)))
        if tick_d <= 0:
            return float(raw)
        return float((raw / tick_d).to_integral_value(
            rounding=ROUND_CEILING) * tick_d)
    except Exception:
        return None


def record_trade_ids(client, ledger, trade_ids, cycle=None):
    """Book actual trade rows for already-submitted order trade ids."""
    wanted = {str(x) for x in (trade_ids or ()) if x}
    if ledger is None or not wanted:
        return dict(found=[], pending=[], failed=[], missing=sorted(wanted))
    try:
        trades = sdk_items_complete(client.list_account_trades())
    except Exception as exc:
        ledger.record_transaction('trade_lookup_failed', cycle=cycle,
                                  error=f'{type(exc).__name__}: {exc}',
                                  extra=dict(trade_ids=sorted(wanted)))
        return dict(found=[], pending=[], failed=[], missing=sorted(wanted),
                    error=f'{type(exc).__name__}: {exc}')
    found, pending, failed = [], [], []
    confirmed_rows, pending_rows = [], []
    seen = set()
    for trade in trades:
        tid = _text_value(_g(trade, 'id', 'trade_id', default=''))
        if tid not in wanted:
            continue
        seen.add(tid)
        try:
            live_ledger.validate_trade_row(trade)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f'account trade {tid!r} validation failed: {exc}') from exc
        status = _trade_status(trade)
        if status is None:
            raise ValueError(f'account trade {tid!r} has no status')
        if status == _FILL_CONFIRMED:
            ledger.record_fill(trade, cycle=cycle)
            found.append(tid)
            confirmed_rows.append(normalize_trade_text(trade))
        elif status == _FILL_FAILED:
            ledger.record_failed_trade(trade, cycle=cycle)
            failed.append(tid)
        else:
            ledger.record_pending_trade(trade, cycle=cycle)
            pending.append(tid)
            pending_rows.append(normalize_trade_text(trade))
    missing = sorted(wanted - seen)
    if missing:
        ledger.record_transaction(
            'trade_lookup_pending', cycle=cycle,
            extra=dict(trade_ids=missing))
    return dict(found=found, pending=pending, failed=failed, missing=missing,
                confirmed_trades=confirmed_rows,
                pending_trades=pending_rows)


def normalize_trade_text(trade):
    try:
        import live_ledger
        return live_ledger.normalize_trade(trade)
    except Exception:
        return {'trade_id': _text_value(_g(trade, 'id', 'trade_id',
                                          default=''))}


def flatten_positions(client, conditions=None, tokens=None, dry=True,
                      slippage=0.02, min_price=None, order_type='FAK',
                      ledger=None, cycle=None, wait_timeout_s=60.0,
                      state=None):
    """Cancel resting quotes for selected conditions, then sell open shares.

    This is an operator-controlled exit path, never an automatic strategy
    action.  Market SELL orders use FAK with a ``min_price`` floor derived from
    the current best bid minus ``slippage``; the floor is never below the
    market tick.  All resting orders on a selected condition are cancelled and
    confirmed before the first sell, so a stale BUY cannot fill against the
    inventory being liquidated.

    ``dry=True`` only reads books/positions and prints the plan.  Live callers
    must require ``--live --confirm-live`` and the global live unlock.
    """
    guard_ok, guard_remaining = True, {}
    if not dry:
        guard_ok, guard_remaining = resolve_ambiguous_order_guards(
            client, ledger, cycle=cycle, state=state)
    else:
        # A dry run must report the guard without cancelling anything.  The
        # live path above resolves it with exchange-side verification.
        try:
            state_guards = _active_ambiguous_guards(state)
            ledger_guards = (live_ledger.open_order_ambiguities(ledger)
                             if ledger is not None else {})
            guard_remaining = _merge_ambiguous_guards(
                state_guards, ledger_guards)
            guard_ok = not guard_remaining
        except Exception as exc:
            print('flatten guard read failed:',
                  type(exc).__name__, str(exc)[:120])
            guard_ok = False
            guard_remaining = {}
    if not guard_ok:
        result = dict(ok=False, dry=dry, sold=[], skipped=[], errors=[
            'ambiguity guard is unresolved; no pre-cancel or sell sent'],
            cancelled=0, conditions=sorted(
                str(c) for c in (conditions or ()) if c),
            ambiguous_guards=guard_remaining)
        if not dry and ledger is not None:
            try:
                ledger.record_transaction(
                    'flatten_aborted', cycle=cycle,
                    error=result['errors'][0], extra=guard_remaining)
            except Exception as exc:
                print('flatten abort ledger write failed:',
                      type(exc).__name__, str(exc)[:120])
        print(json.dumps(result, indent=1, default=str))
        return result
    user = _funder(client)
    if not user:
        return dict(ok=False, dry=dry, sold=[], skipped=[],
                    errors=['no wallet known; set POLY_FUNDER or use a '
                            'SecureClient with a wallet'])
    wanted_conditions = {str(c).lower() for c in (conditions or ()) if c}
    wanted_tokens = {str(t) for t in (tokens or ()) if t}
    try:
        rows = sdk_items_complete(client.list_positions(
            user=user, status='OPEN', page_size=100))
    except Exception as exc:
        return dict(ok=False, dry=dry, sold=[], skipped=[],
                    errors=[f'position listing failed: '
                            f'{type(exc).__name__}: {exc}'])
    if not rows:
        error = ('OPEN position listing is empty; cannot prove there are no '
                 'positions to flatten')
        result = dict(ok=False, dry=dry, sold=[], skipped=[], errors=[error],
                      cancelled=0, conditions=sorted(
                          str(c) for c in (conditions or ()) if c))
        if not dry and ledger is not None:
            try:
                ledger.record_transaction(
                    'flatten_aborted', cycle=cycle, error=error)
            except Exception as exc:
                print('flatten abort ledger write failed:',
                      type(exc).__name__, str(exc)[:120])
        print(json.dumps(result, indent=1, default=str))
        return result
    selected = []
    selected_by_token = {}
    pre_skipped = []
    for row in rows:
        cond = _position_condition(row)
        token = _position_token(row)
        if wanted_conditions and cond.lower() not in wanted_conditions:
            continue
        if wanted_tokens and token not in wanted_tokens:
            continue
        try:
            size = float(_g(row, 'current_size', 'size', default=0.0) or 0.0)
        except (TypeError, ValueError):
            size = 0.0
        if size <= 1e-9 or not token:
            continue
        if not cond:
            pre_skipped.append(dict(
                asset_id=token, size=size,
                reason='position has no condition id; pre-cancel cannot be proven'))
            continue
        cost = _position_cost(row, size)
        prior = selected_by_token.get(token)
        if prior is not None:
            selected_by_token[token] = (
                prior[0], prior[1], token, prior[3] + size, prior[4] + cost)
        else:
            selected_by_token[token] = (row, cond, token, size, cost)
    selected = list(selected_by_token.values())

    try:
        open_orders = sdk_items_complete(client.list_open_orders())
    except Exception as exc:
        message = (f'open-order listing failed before flatten: '
                   f'{type(exc).__name__}: {exc}')
        if not dry:
            return dict(ok=False, dry=dry, sold=[], skipped=[],
                        errors=[message])
        open_orders = []
        listing_warning = message
    else:
        listing_warning = None
    cancel_conditions = {cond for _row, cond, _token, _size, _cost in selected
                         if cond}
    for order in open_orders:
        cond = _text_value(_g(order, 'condition_id', 'conditionId',
                              'market', default=None))
        token = _text_value(_g(order, 'asset_id', 'token_id', default=None))
        if wanted_conditions and cond.lower() not in wanted_conditions:
            continue
        if wanted_tokens and token not in wanted_tokens:
            continue
        if cond:
            cancel_conditions.add(cond)
        elif not dry:
            return dict(ok=False, dry=dry, sold=[], skipped=[],
                        errors=['open order has no condition id; cannot '
                                'prove pre-flatten cancellation'])
    cancel_conditions = sorted(cancel_conditions)
    result = dict(ok=True, dry=dry, sold=[], skipped=list(pre_skipped), errors=[],
                  cancelled=0, conditions=cancel_conditions,
                  user=user, order_type=order_type)
    if listing_warning:
        result['warnings'] = [listing_warning]
    if not dry and ledger is not None:
        ledger.record_transaction('flatten_started', cycle=cycle,
                                  extra=dict(dry=dry, conditions=cancel_conditions,
                                             tokens=sorted(
                                                 token for _r, _c, token, _s, _cost
                                                 in selected),
                                             slippage=float(slippage),
                                             min_price=min_price))
    if dry:
        for row, cond, token, size, cost_basis in selected:
            sell_size = _sell_shares(size)
            if sell_size <= 0:
                result['skipped'].append(dict(
                    condition_id=cond, asset_id=token, size=size,
                    reason='position is below SELL share precision'))
                continue
            try:
                book = client.get_order_book(asset_id=token)
                bid = _best_bid(book)
                tick = float(getattr(book, 'tick_size',
                                     getattr(book, 'tick', CFG.get('tick', 0.01)))
                             or CFG.get('tick', 0.01))
            except Exception as exc:
                result['skipped'].append(dict(
                    condition_id=cond, asset_id=token, size=size,
                    reason=f'book failed: {type(exc).__name__}'))
                continue
            if bid is None:
                result['skipped'].append(dict(
                    condition_id=cond, asset_id=token, size=size,
                    reason='no bid'))
                continue
            floor = _sell_floor(bid, slippage, tick, min_price=min_price)
            if floor is None or not math.isfinite(floor):
                result['skipped'].append(dict(
                    condition_id=cond, asset_id=token, size=size,
                    reason='invalid SELL tick/price'))
                continue
            sell_cost_basis = (cost_basis * sell_size / size
                               if size > 0 else 0.0)
            result['sold'].append(dict(
                condition_id=cond, asset_id=token, size=sell_size,
                position_size=size, entry_cost=sell_cost_basis,
                best_bid=bid, min_price=floor, dry=True,
                dust=size - sell_size))
        print(json.dumps(result, indent=1, default=str))
        return result

    if cancel_conditions:
        n, confirmed = cancel_orders_for_conditions(
            client, cancel_conditions, ledger=ledger, cycle=cycle,
            reason='pre_flatten', state=state)
        result['cancelled'] = n
        if not confirmed:
            result['ok'] = False
            result['errors'].append(
                'pre-flatten cancellation was not confirmed; no sell sent')
            if not dry and ledger is not None:
                ledger.record_transaction('flatten_aborted', cycle=cycle,
                                          error=result['errors'][0])
            return result

    min_floor = 0.0 if min_price is None else float(min_price)
    for row, cond, token, size, cost_basis in selected:
        sell_size = _sell_shares(size)
        if sell_size <= 0:
            result['skipped'].append(dict(
                condition_id=cond, asset_id=token, size=size,
                reason='position is below SELL share precision'))
            continue
        outcome = _text_value(_g(row, 'outcome', default=''))
        try:
            book = client.get_order_book(asset_id=token)
            bid = _best_bid(book)
            tick = float(getattr(book, 'tick_size',
                                 getattr(book, 'tick', CFG.get('tick', 0.01)))
                         or CFG.get('tick', 0.01))
            min_order = float(getattr(book, 'min_order_size', 0)
                              or CFG.get('min_size', 5) or 5)
        except Exception as exc:
            result['skipped'].append(dict(
                condition_id=cond, asset_id=token, size=size,
                reason=f'book failed: {type(exc).__name__}'))
            continue
        if bid is None:
            result['skipped'].append(dict(
                condition_id=cond, asset_id=token, size=size,
                reason='no bid; refusing to dump at zero'))
            continue
        if sell_size + 1e-9 < min_order:
            result['skipped'].append(dict(
                condition_id=cond, asset_id=token, size=sell_size,
                reason=f'below exchange min order size {min_order:g}'))
            continue
        floor = _sell_floor(bid, slippage, tick,
                            min_price=min_floor if min_price is not None
                            else None)
        if floor is None or not math.isfinite(floor):
            result['skipped'].append(dict(
                condition_id=cond, asset_id=token, size=sell_size,
                reason='invalid SELL tick/price'))
            continue
        if floor > float(bid) + 1e-9:
            result['skipped'].append(dict(
                condition_id=cond, asset_id=token, size=sell_size,
                reason=f'min-price floor {floor:g} above best bid {bid:g}'))
            continue
        sell_cost_basis = cost_basis * sell_size / size if size > 0 else 0.0
        intent = dict(cond=cond, token=token, leg=outcome.lower() or None,
                      side='SELL', post_only=False, price=floor, size=sell_size,
                      tick=tick)
        if not dry and ledger is not None:
            ledger.record_order_intent(intent, cycle=cycle, action='sell')
        try:
            response = client.place_market_order(
                asset_id=token, side='SELL', shares=sell_size,
                min_price=str(floor), order_type=order_type)
        except Exception as exc:
            ambiguous = _record_tx_submission_error(
                ledger, 'sell', cond, sell_size, exc, cycle,
                extra=dict(asset_id=token, order_type=order_type,
                           min_price=floor, position_size=size))
            submission_status = 'outcome unknown' if ambiguous else 'failed'
            result['ok'] = False
            result['errors'].append(
                f'sell {token[:12]} {submission_status}: '
                f'{type(exc).__name__}: {exc}')
            if ambiguous:
                result.setdefault('pending', []).append(dict(
                    condition_id=cond, asset_id=token, size=sell_size,
                    error=f'{type(exc).__name__}: {exc}'))
                if not _cancel_ambiguous_batch(
                        client, [token], ledger=ledger, cycle=cycle,
                        state=state):
                    result['errors'].append(
                        f'sell {token[:12]} ambiguous-order cleanup was not confirmed')
            continue
        if not dry and ledger is not None:
            try:
                ledger.record_order_result(intent, response, cycle=cycle)
            except Exception as exc:
                result['ok'] = False
                result['errors'].append(
                    f'sell {token[:12]} accepted but its result could not be '
                    f'durably recorded: {type(exc).__name__}: {exc}')
                pending_entry = dict(
                    condition_id=cond, asset_id=token, size=sell_size,
                    order_id=getattr(response, 'order_id', None),
                    trade_ids=list(getattr(response, 'trade_ids', ()) or ()),
                    error=f'{type(exc).__name__}: {exc}')
                result.setdefault('pending', []).append(pending_entry)
                try:
                    ledger.record_transaction(
                        'sell_settlement_pending', condition_id=cond,
                        amount=sell_size, cycle=cycle,
                        error=pending_entry['error'], extra=pending_entry)
                except Exception as ledger_exc:
                    print('  accepted sell pending ledger write failed:',
                          type(ledger_exc).__name__, str(ledger_exc)[:120])
                if not _cancel_ambiguous_batch(
                        client, [token], ledger=ledger, cycle=cycle,
                        state=state):
                    result['errors'].append(
                        f'sell {token[:12]} accepted-result cleanup was not '
                        'confirmed')
                continue
        if not getattr(response, 'ok', False):
            result['ok'] = False
            result['errors'].append(
                f'sell {token[:12]} rejected: '
                f'{getattr(response, "code", "?")} '
                f'{getattr(response, "message", "")}')
            continue
        entry = dict(condition_id=cond, asset_id=token, size=sell_size,
                     position_size=size, best_bid=bid, min_price=floor,
                     entry_cost=sell_cost_basis, min_order_size=min_order,
                     order_id=getattr(response, 'order_id', None),
                     trade_ids=list(getattr(response, 'trade_ids', ()) or ()),
                     tx_hashes=list(getattr(response, 'transactions_hashes', ())
                                    or ()))
        trade_ids = list(getattr(response, 'trade_ids', ()) or ())
        if not trade_ids:
            result['ok'] = False
            result['errors'].append(
                f'sell {token[:12]} accepted but returned no trade ids; '
                'fill is not yet proven')
            pending_entry = dict(
                condition_id=cond, asset_id=token, size=sell_size,
                order_id=getattr(response, 'order_id', None),
                trade_ids=[], error='accepted sell returned no trade ids')
            result.setdefault('pending', []).append(pending_entry)
            if not dry and ledger is not None:
                try:
                    ledger.record_transaction(
                        'sell_settlement_pending', condition_id=cond,
                        amount=sell_size, cycle=cycle,
                        error=pending_entry['error'], extra=pending_entry)
                except Exception as exc:
                    print('  accepted sell pending ledger write failed:',
                          type(exc).__name__, str(exc)[:120])
            order_id = pending_entry['order_id']
            if not _cancel_ambiguous_batch(
                    client, [token], ledger=ledger, cycle=cycle, state=state,
                    required_order_id=order_id,
                    guarded_order_ids=((order_id,) if order_id else ())):
                result['errors'].append(
                    f'sell {token[:12]} accepted-order cleanup was not '
                    'confirmed')
            result['sold'].append(entry)
            continue
        if trade_ids and hasattr(client, 'wait_for_order_fill_settlement'):
            try:
                txs = client.wait_for_order_fill_settlement(
                    response, timeout_s=wait_timeout_s)
                entry['tx_hashes'] = list(txs or ())
                if not dry and ledger is not None:
                    for tx in entry['tx_hashes']:
                        ledger.record_transaction('sell_settled',
                                                  condition_id=cond,
                                                  tx_hash=str(tx),
                                                  amount=sell_size, cycle=cycle,
                                                  extra=entry)
            except Exception as exc:
                entry['settlement_error'] = f'{type(exc).__name__}: {exc}'
                terminal = _is_terminal_tx_error(exc)
                entry['settlement_terminal'] = terminal
                result['ok'] = False
                result['errors'].append(
                    f'sell {token[:12]} settlement '
                    f'{"failed" if terminal else "is not confirmed"}: '
                    f'{entry["settlement_error"]}')
                if not dry and ledger is not None:
                    ledger.record_transaction(
                        ('sell_settlement_failed' if terminal
                         else 'sell_settlement_pending'), condition_id=cond,
                        amount=sell_size, cycle=cycle,
                        error=entry['settlement_error'], extra=entry)
        elif trade_ids:
            entry['settlement_error'] = 'client has no settlement waiter'
            result['ok'] = False
            result['errors'].append(
                f'sell {token[:12]} accepted but settlement cannot be proven')
        if not dry and ledger is not None and trade_ids:
            try:
                entry['trade_lookup'] = record_trade_ids(
                    client, ledger, trade_ids, cycle=cycle)
            except Exception as exc:
                entry['trade_lookup_error'] = f'{type(exc).__name__}: {exc}'
                result['ok'] = False
                result['errors'].append(
                    f'sell {token[:12]} trade ledger reconciliation failed: '
                    f'{entry["trade_lookup_error"]}')
                result.setdefault('pending', []).append(dict(
                    condition_id=cond, asset_id=token, size=sell_size,
                    order_id=entry.get('order_id'), trade_ids=trade_ids,
                    error=entry['trade_lookup_error']))
                try:
                    ledger.record_transaction(
                        'sell_settlement_pending', condition_id=cond,
                        amount=sell_size, cycle=cycle,
                        error=entry['trade_lookup_error'], extra=entry)
                except Exception as ledger_exc:
                    print('  sell trade-id pending ledger write failed:',
                          type(ledger_exc).__name__, str(ledger_exc)[:120])
                if not _cancel_ambiguous_batch(
                        client, [token], ledger=ledger, cycle=cycle,
                        state=state):
                    result['errors'].append(
                        f'sell {token[:12]} trade-ledger cleanup was not '
                        'confirmed')
                result['sold'].append(entry)
                continue
            lookup = entry['trade_lookup']
            if (lookup.get('missing') or lookup.get('pending')
                    or lookup.get('failed') or lookup.get('error')):
                result['ok'] = False
                result['errors'].append(
                    f'sell {token[:12]} trade ledger reconciliation is incomplete: '
                    f'{lookup}')
            confirmed_rows = lookup.get('confirmed_trades') or []
            sold_shares = sum(_num(t.get('size')) for t in confirmed_rows)
            if sold_shares > 0 and sell_size > 0:
                avg_cost = sell_cost_basis / sell_size
                proceeds = sum(_num(t.get('size')) * _num(t.get('price'))
                               for t in confirmed_rows)
                realized_cost = sold_shares * avg_cost
                pnl = proceeds - realized_cost
                fee_rate_bps = max((_num(t.get('fee_rate_bps'))
                                    for t in confirmed_rows), default=0.0)
                fee_estimate = proceeds * fee_rate_bps / 10000.0
                entry['realized'] = dict(
                    condition_id=cond, asset_id=token, leg=outcome.lower() or None,
                    shares=sold_shares, proceeds=proceeds,
                    cost=realized_cost, pnl=pnl,
                    fee_rate_bps=fee_rate_bps,
                    fee_estimate=fee_estimate,
                    pnl_after_fee_estimate=pnl - fee_estimate)
                ledger.append(
                    'sell_realized', entry['realized'],
                    cycle=cycle,
                    key=('sell_realized', cond, tuple(lookup.get('found') or ())))
        result['sold'].append(entry)

    if result['skipped'] and not dry:
        result['ok'] = False
        result['errors'].append(
            f"{len(result['skipped'])} position(s) were not sold; see skipped")
    try:
        after_rows = sdk_items_complete(client.list_positions(
            user=user, status='OPEN', page_size=100))
        after = {}
        for row in after_rows:
            token = _position_token(row)
            if not token:
                continue
            after[token] = after.get(token, 0.0) + float(
                _g(row, 'current_size', 'size', default=0.0) or 0.0)
        remaining = {}
        dust = {}
        for entry in result['sold']:
            token = entry['asset_id']
            held = after.get(token, 0.0)
            minimum = float(entry.get('min_order_size')
                            or CFG.get('min_size', 5) or 5)
            if 1e-6 < held < minimum - 1e-9:
                dust[token] = held
                held = 0.0
            remaining[token] = held
        result['remaining'] = remaining
        if dust:
            result['dust_remaining'] = dust
            result['warnings'] = list(result.get('warnings') or ()) + [
                f'{len(dust)} token(s) retain dust below the exchange minimum']
        if any(value > 1e-6 for value in remaining.values()):
            result['ok'] = False
            result['errors'].append('some shares remain after FAK sells')
        if not dry and ledger is not None:
            collateral = None
            try:
                _raw, collateral = fetch_collateral(client)
            except Exception:
                pass
            ledger.record_position_snapshot(
                after_rows, cycle=cycle, phase='post_flatten',
                collateral_usd=collateral)
    except Exception as exc:
        result['ok'] = False
        result['errors'].append(
            f'post-sell reconciliation failed: {type(exc).__name__}: {exc}')
    if not dry and ledger is not None:
        ledger.record_transaction(
            'flatten_reconciled' if result['ok'] else 'flatten_incomplete',
            cycle=cycle,
            error='; '.join(result['errors']) or None,
            extra=dict(sold=result['sold'], skipped=result['skipped'],
                       remaining=result.get('remaining'),
                       dust_remaining=result.get('dust_remaining')))
    print(json.dumps(result, indent=1, default=str))
    return result


# ---------------------------------------------------------------- CLI
def cmd_check(client, live=False):
    ok = True
    print("clob host     :", HOST)
    print("exchange      :", x2.EXCHANGE_V2, "(Polymarket CTF Exchange v2)")
    print("  domain      : name=%r version=%r chain=137"
          % (x2.DOMAIN_NAME, x2.DOMAIN_VERSION))
    print("  collateral  : pUSD", x2.COLLATERAL)
    print("ctf           :", ctf.CTF_ADDR)
    print("ctf collateral: wcol", ctf.WCOL_ADDR, "(neg-risk positions)")
    print("adapter       :", ctf.NEG_RISK_ADAPTER)
    print("  (verify with: python3 scripts/verify_merge_path.py --cond <id>)")
    print("  verify fmt  : python3 scripts/exchange_v2.py --verify")
    uni = json.load(open('data/tape/universe.json'))
    tok = str(uni[0]['yes'])
    try:
        ob = client.get_order_book(asset_id=tok)
        print("sample book   :", tok[:14], "bids", len(ob.bids), "asks", len(ob.asks),
              "tick", ob.tick_size, "neg_risk", ob.neg_risk)
    except Exception as e:
        print("sample book   : ERROR", type(e).__name__, str(e)[:120])
        ok = False
    if live:
        print("signer        :", getattr(client, 'signer', None))
        print("wallet type   :", getattr(client, 'wallet_type', None))
        for label, fn in (
                ("gasless ready ", lambda: client.is_gasless_ready()),
                ("approvals     ", lambda: client.get_trading_approvals_state()),
                ("collateral bal", lambda: client.get_balance_allowance(asset_type='COLLATERAL'))):
            try:
                print(f"  {label}:", fn())
            except Exception as e:
                print(f"  {label}: ERROR", type(e).__name__, str(e)[:120])
    return ok


def cmd_probe_order(client, live):
    """Smallest possible end-to-end test of the v2 order body against /order.

    Picks one real weather token, computes a price FAR below the best bid (so a
    post-only BUY can never cross/fill), places a minimum-size order, confirms
    the CLOB ACCEPTED it, then cancels it.  This is the one link that cannot be
    proven offline: that the live /order endpoint accepts our CTF-Exchange-v2
    signed order.  Live execution is currently disabled until a dedicated
    one-shot authorization and durable ledger protocol exists; the dry-run
    planning path remains available.
    """
    if live:
        print('PROBE FAILED: live probe protocol is disabled; no order was sent')
        return False
    import math
    books, tok, vol, tick, pys = load_ctx()
    cand = None
    for cond, b in books.items():
        t = tok.get(cond)
        if not t:
            continue
        yb, ya = b.get('yes_bid'), b.get('yes_ask')
        if yb and ya and ya > yb:
            tickv = float(b.get('tick') or (tick or {}).get(cond) or CFG['tick'])
            price = math.floor((float(yb) - 3 * tickv) / tickv) * tickv
            price = round(max(tickv, price), 6)
            # Never let a low-priced book turn the "far below bid" probe into a
            # bid-crossing order.  Require at least three ticks of clearance.
            if price >= float(yb) - 1e-9:
                continue
            cand = (cond, b, t, tickv, price)
            break
    if not cand:
        print("probe-order: no two-sided weather book found")
        return False
    cond, b, t, tickv, price = cand
    asset = str(t[0])
    size = 5
    try:
        ob = client.get_order_book(asset_id=asset)
        minsz = float(getattr(ob, 'min_order_size', 0) or 0)
        if minsz > size:
            size = minsz
    except Exception as e:
        print("  (get_order_book skipped:", type(e).__name__, ")")
    print(f"probe order: cond {cond[:14]}  YES {asset[:14]}")
    print(f"  best bid/ask {b['yes_bid']}/{b['yes_ask']}  tick {tickv}")
    print(f"  placing BUY {size:g} @ {price} (post_only, {3} ticks below bid -> cannot cross)")
    if not live:
        print("  DRY RUN: not sent (add --live --confirm-live)")
        return True
    try:
        r = client.place_limit_order(asset_id=asset, price=str(price), size=str(size),
                                     side='BUY', post_only=True)
    except Exception as e:
        print("  PROBE FAILED: place_limit_order raised", type(e).__name__, str(e)[:200])
        return False
    ok = bool(getattr(r, 'ok', False)) or type(r).__name__.startswith('Accepted')
    oid = getattr(r, 'order_id', None)
    print(f"  response: {type(r).__name__} ok={getattr(r,'ok',None)} order_id={oid}")
    if not ok:
        print("  PROBE FAILED: CLOB rejected the v2 order ->", r)
        return False
    print("  CLOB ACCEPTED the CTF-Exchange-v2 order  <-- key result")
    try:
        found = any(str(getattr(o, 'id', '')) == str(oid)
                    for o in sdk_items_complete(client.list_open_orders()))
        print("  order visible in open orders:", found)
    except Exception as e:
        print("  (list_open_orders:", type(e).__name__, ")")
    if not oid:
        print("  PROBE FAILED: accepted response has no order id; cannot prove cancel")
        return False
    try:
        response = client.cancel_order(order_id=str(oid))
        _n, fails = cancel_result(response, expected=[str(oid)])
        remaining = [o for o in sdk_items_complete(client.list_open_orders())
                     if str(getattr(o, 'id', '')) == str(oid)]
        if fails or remaining:
            print("  PROBE FAILED: probe order cancel was not confirmed:",
                  fails or f'{len(remaining)} order(s) still open')
            return False
        print("  cancelled probe order", oid)
    except Exception as e:
        print("  PROBE FAILED: could not confirm probe-order cancel:",
              type(e).__name__, str(e)[:120])
        return False
    return True


def cmd_preflight(client, required_collateral=None):
    """Read-only GO / NO-GO readiness report before trading (places NO orders).

    Checks, in the order they bite in practice:
      1. signer EOA / trading wallet / wallet type (deposit/proxy/EOA)
      2. gasless relayer readiness
      3. trading approvals (ERC-20 collateral + ERC-1155 CTF) -- the #1 blocker
      4. collateral (pUSD) balance
      5. a sample weather token's conditional balance
      6. current open orders + positions on the trading wallet
    """
    print("=== LIVE PREFLIGHT (read-only; no orders are placed) ===")
    ok = True

    def row(label, val, good=None):
        nonlocal ok
        mark = ""
        if good is True:
            mark = "  OK"
        elif good is False:
            mark = "  <-- ACTION NEEDED"
            ok = False
        print(f"  {label:<18}: {val}{mark}")

    required_collateral = (None if required_collateral is None
                           else float(required_collateral))
    if (required_collateral is not None
            and (not math.isfinite(required_collateral)
                 or required_collateral < 0)):
        row("collateral target", f"invalid {required_collateral!r}", False)
        required_collateral = None
    strict = required_collateral is not None

    row("signer (EOA)", getattr(client, 'signer', None))
    row("trading wallet", getattr(client, 'wallet', None))
    row("wallet type", getattr(client, 'wallet_type', None))

    try:
        row("gasless ready", client.is_gasless_ready(),
            bool(client.is_gasless_ready()))
    except Exception as e:
        row("gasless ready", f"ERROR {type(e).__name__}: {str(e)[:80]}", False)

    # --- approvals: on-chain ground truth (the SDK view includes the *perps*
    # deposit contract, which is irrelevant to weather trading and would
    # otherwise false-negative a perfectly trade-ready wallet) ---
    wallet = _funder(client)
    try:
        appr = ctf.weather_approvals(wallet)
        for label, good in appr.items():
            if good is None and strict:
                row(label, "RPC ? (required live check)", False)
            else:
                row(label, "ok" if good else
                    ("RPC ?" if good is None else "MISSING"),
                    None if good is None else good)
    except Exception as e:
        row("on-chain approvals", f"ERROR {type(e).__name__}: {str(e)[:80]}", False)
    try:
        stt = client.get_trading_approvals_state()
        extra = []
        miss = getattr(stt, 'missing', None)
        for a in (getattr(miss, 'erc20', ()) or ()):
            extra.append("erc20 " + str(_g(a, 'token_address', 'token', default='?'))[:12]
                         + "->" + str(_g(a, 'spender_address', 'spender', default='?'))[:12])
        for a in (getattr(miss, 'erc1155', ()) or ()):
            extra.append("erc1155 " + str(_g(a, 'token_address', 'token', default='?'))[:12]
                         + "->" + str(_g(a, 'operator_address', 'operator', default='?'))[:12])
        note = "fully approved" if getattr(stt, 'is_fully_approved', False) \
            else ("also-missing: " + ", ".join(extra) if extra else "partial")
        print(f"  {'SDK approvals':<18}: {note}  (perps-deposit items are IRRELEVANT here)")
        if extra:
            print("        -> fix: python3 -c \"from polymarket import SecureClient;"
                  " import os; SecureClient.create(private_key=os.environ['PRIVATE_KEY']).setup_trading_approvals()\"")
    except Exception as e:
        print("  SDK approvals     : ERROR", type(e).__name__, str(e)[:80])

    usd = None
    try:
        ba = client.get_balance_allowance(asset_type='COLLATERAL')
        raw = float(_g(ba, 'balance', default=0) or 0)
        usd = raw / 1e6
        enough = (required_collateral is None
                  or usd + 1e-6 >= required_collateral)
        target = ('' if required_collateral is None
                  else f" / required {required_collateral:,.2f}")
        row("collateral (pUSD)", f"{usd:,.2f}{target}  (raw {raw:g})",
            raw > 0 and enough)
        if raw <= 0:
            print("        -> fund the wallet or wrap USDC.e -> pUSD via")
            print("           CollateralOnramp before expecting new BUY quotes.")
        elif not enough:
            print(f"        -> fund at least ${required_collateral:,.2f} pUSD "
                  "for the selected profile's exposure cap.")
    except Exception as e:
        row("collateral (pUSD)", f"ERROR {type(e).__name__}: {str(e)[:80]}", False)

    if usd is not None:
        try:
            chain_raw = ctf.erc20_balance(ctf.PUSD_ADDR, wallet)
        except Exception as e:
            chain_raw = None
            print(f"  {'on-chain pUSD':<18}: ERROR {type(e).__name__}: {str(e)[:80]}")
        if chain_raw is None:
            if strict:
                row("on-chain pUSD", "UNKNOWN (RPC unavailable)", False)
            else:
                print(f"  {'on-chain pUSD':<18}: UNKNOWN (RPC unavailable; "
                      "CLOB balance remains the placement guard)")
        else:
            chain_usd = chain_raw / 1e6
            chain_enough = (required_collateral is None
                            or chain_usd + 1e-6 >= required_collateral)
            row("on-chain pUSD", f"{chain_usd:,.2f}", chain_enough)
            if usd > chain_usd + 1e-6:
                row("CLOB vs chain", f"CLOB {usd:,.2f} > chain {chain_usd:,.2f}",
                    False)
            else:
                print(f"  {'CLOB vs chain':<18}: "
                      f"CLOB {usd:,.2f} <= chain {chain_usd:,.2f}  OK")

    try:
        tok = str(json.load(open('data/tape/universe.json'))[0]['yes'])
        ba = client.get_balance_allowance(asset_type='CONDITIONAL', token_id=tok)
        raw = float(_g(ba, 'balance', default=0) or 0)
        print(f"  {'sample cond bal':<18}: {raw/1e6:,.4f} sh  ({tok[:14]})")
    except Exception as e:
        print("  sample cond bal   : ERROR", type(e).__name__, str(e)[:80])

    try:
        print(f"  {'open orders':<18}: {len(sdk_items_complete(client.list_open_orders()))}")
    except Exception as e:
        row("open orders", f"ERROR {type(e).__name__}: {str(e)[:80]}", False)
    try:
        print(f"  {'positions':<18}: {len(sdk_items_complete(client.list_positions(user=_funder(client))))}")
    except Exception as e:
        row("positions", f"ERROR {type(e).__name__}: {str(e)[:80]}", False)

    # settlement side: what this wallet could reclaim right now (read-only)
    for label, status in (("mergeable pairs", 'MERGEABLE'), ("redeemable", 'REDEEMABLE')):
        try:
            rows = sdk_items_complete(client.list_positions(user=_funder(client), status=status,
                                                   page_size=100))
            tot = 0.0
            for r in rows:
                try:
                    tot += float(getattr(r, 'current_value', 0) or 0)
                except Exception:
                    pass
            print(f"  {label:<18}: {len(rows)} rows, ~${tot:,.2f} reclaimable")
        except Exception as e:
            row(label, f"ERROR {type(e).__name__}: {str(e)[:80]}", False)

    print("=== VERDICT:",
          "READY to place post-only maker orders" if ok
          else "NOT READY -- resolve the ACTION NEEDED items above", "===")
    return ok


def cmd_sign_check(client):
    """Sign one real weather order with the SDK and cross-check it against the
    independent, on-chain-verified reference in scripts/exchange_v2.py."""
    key = _env_private_key()
    if not key:
        print("--sign-check needs PRIVATE_KEY or POLYMARKET_PRIVATE_KEY "
              "(any throwaway key; nothing is sent)")
        return
    from eth_account import Account
    from polymarket import SecureClient
    acct = Account.from_key(key)
    funder = os.environ.get('POLY_FUNDER')
    if not funder:
        # No funder given: use the POLY_PROXY wallet derived from THIS signer so
        # the check exercises the exact path a live account uses (POLY_PROXY /
        # signatureType 1).  Passing an unrelated address would instead fall into
        # the SDK's DEPOSIT_WALLET+SESSION_KEY fallback, whose signature is a
        # *wrapped* variant -- a different format than live trading emits.
        from polymarket._internal.wallet import derive_proxy_wallet_address
        from polymarket._internal.environment import get_environment_config
        from polymarket.environments import PRODUCTION
        funder = derive_proxy_wallet_address(
            acct.address, get_environment_config(PRODUCTION).wallet_derivation)
        print("(no POLY_FUNDER: using derived POLY_PROXY wallet", funder,
              "-- local sign-only check)")
    # --sign-check sends nothing and must not need an on-chain wallet or a
    # Builder/Relayer API key: skip the deploy/exists gate entirely.
    SecureClient._ensure_wallet_ready = lambda self: self
    sc = SecureClient.create(private_key=key, wallet=funder)
    tok = str(json.load(open('data/tape/universe.json'))[0]['yes'])
    so = sc.create_limit_order(asset_id=tok, price='0.05', size='5',
                               side='BUY', post_only=True)
    o = dict(salt=int(so.salt), maker=so.maker, signer=so.signer,
             tokenId=str(so.token_id), makerAmount=str(so.maker_amount),
             takerAmount=str(so.taker_amount), side=0,
             signatureType=int(so.signature_type), timestamp=int(so.timestamp),
             metadata=bytes.fromhex(so.metadata.replace('0x', '')),
             builder=bytes.fromhex(so.builder.replace('0x', '')))
    sig = so.signature.replace('0x', '')
    trailer = sig[130:] if int(so.signature_type) == x2.SIG_POLY_1271 else None
    print("token          :", tok)
    print("signatureType  :", so.signature_type, " maker:", so.maker)
    # Cross-check the SDK's signed order against the independent reference:
    if int(so.signature_type) in (x2.SIG_EOA, x2.SIG_POLY_PROXY):
        # plain ECDSA over orderHash: recovery must reproduce the order's signer,
        # which proves the SDK signed the same structHash our reference computes.
        rec = Account._recover_hash(x2.order_hash(o), signature=so.signature)
        print("SDK sig ↔ ref  : ECDSA recovers", rec,
              "  match signer:", rec.lower() == o['signer'].lower())
    elif trailer is not None:
        # ERC-1271 wallet (sigType 3): the ECDSA part is validated on-chain by the
        # wallet's isValidSignature, so local recovery does not apply.  The 1271
        # trailer must still reproduce our domain + structHash + type string + len.
        same = trailer == x2.poly1271_trailer(o)
        print("SDK sig ↔ ref  : 1271 trailer == domain+structHash+type+len:", same)
        if not same:
            print("                 (session-signature wrapping; only session-key "
                  "wallets emit this)")
    else:
        print("SDK sig ↔ ref  : (unrecognised signature type", so.signature_type, ")")
    # a plain-EOA order is fully verifiable against the exchange on-chain
    eo = x2.build_order(token_id=tok, side=x2.SIDE_BUY, size=5, price=0.05,
                        maker=acct.address, signer=acct.address, private_key=key,
                        signature_type=x2.SIG_EOA)
    print("EOA order hash : 0x" + x2.order_hash(eo).hex())
    print("on-chain hash  :", x2.hash_order_onchain(eo))
    print("exchange accepts the EOA signature:", x2.validate_order_onchain(eo))


ALLOW_LIVE_MARKER = '/etc/poly-weather/ALLOW_LIVE'


def live_unlocked(marker=ALLOW_LIVE_MARKER, env=None):
    """True only when the operator explicitly unlocked real-money trading.

    Two independent switches, either one suffices:
      * marker file (systemd unit also requires it), or
      * POLY_ALLOW_LIVE=1 in the environment (manual runs on a dev box).

    Default is locked.  Without this check, `--live --confirm-live` bypassed
    the systemd-only guard and could place real orders by accident.
    """
    env = os.environ if env is None else env
    if str(env.get('POLY_ALLOW_LIVE', '')).strip().lower() in ('1', 'true', 'yes'):
        return True
    try:
        return os.path.exists(marker)
    except OSError:
        return False


def require_live_unlocked(marker=ALLOW_LIVE_MARKER, env=None):
    """Exit(2) with a clear message unless live trading is unlocked."""
    if live_unlocked(marker=marker, env=env):
        return
    print("REFUSED: real orders are locked.\n"
          f"  Create {marker} (systemd also checks it) or set POLY_ALLOW_LIVE=1\n"
          "  Only do this after CONCLUSION.md is FINAL and preflight says READY.",
          flush=True)
    raise SystemExit(2)


def apply_config(a):
    """Mirror CLI overrides into BOTH live.CFG and shadow.CFG.

    shadow.make_quotes() reads shadow.CFG, so setting only live.CFG would
    silently leave the live desk on the default (all-temperature, $2k, size 20)
    profile -- the exact config the paper desk showed loses money.
    """
    global HIGHEST_ONLY
    import shadow
    pairs = [('max_exposure', getattr(a, 'max_exposure', None)),
             ('size', getattr(a, 'size', None)),
             ('max_spread', getattr(a, 'max_spread', None)),
             ('min_edge', getattr(a, 'min_edge', None)),
             ('fav_improve_frac', getattr(a, 'fav_improve_frac', None)),
             ('fav_size', getattr(a, 'fav_size', None)),
             ('fav_size_min', getattr(a, 'fav_size_min', None)),
             ('premium_size', getattr(a, 'premium_size', None)),
             ('premium_size_min', getattr(a, 'premium_size_min', None)),
             ('ladder', getattr(a, 'ladder', None)),
             ('book_keep', getattr(a, 'book_keep', None)),
             ('improve', getattr(a, 'improve', None)),
             ('min_p_side', getattr(a, 'min_p_side', None)),
             ('max_mid', getattr(a, 'max_yes_mid', None)),
             ('min_yes_mid', getattr(a, 'min_yes_mid', None)),
             ('min_leg_price', getattr(a, 'min_leg_price', None)),
             ('max_leg_price', getattr(a, 'max_leg_price', None)),
             ('stable_3h_tol', getattr(a, 'stable_3h', None)),
             ('max_no_spread', getattr(a, 'max_no_spread', None)),
             ('nontoxic', bool(getattr(a, 'nontoxic', False))),
             ('exclude_threshold', bool(getattr(a, 'exclude_threshold', False))),
             ('pair_complete_at_cap', getattr(a, 'pair_complete_at_cap', None)),
             ('max_quotes', getattr(a, 'max_quotes', None))]
    for k, v in pairs:
        if v is None:
            continue
        if k != 'fav_improve_frac':
            CFG[k] = v
        shadow.CFG[k] = v
    HIGHEST_ONLY = bool(getattr(a, 'highest_only', False))
    if HIGHEST_ONLY:
        print("highest_only = True", flush=True)


def show_config():
    """Offline, read-only: print the effective quote config + universe size."""
    import shadow
    ctx = load_ctx()
    books, tok, vol, tick, pys = ctx
    saved_stable = shadow.CFG.get('stable_3h_tol')
    if saved_stable is not None:
        shadow.CFG['stable_3h_tol'] = None
    quotes, _ = target_quotes({}, ctx)
    if saved_stable is not None:
        shadow.CFG['stable_3h_tol'] = saved_stable
        print("note: stable_3h disabled for this offline quote count "
              "(live needs 3h warm-up); count below is pre-filter")
    keys = ('size', 'min_size', 'min_edge', 'max_spread', 'mid_tol',
            'min_p_side', 'min_yes_mid', 'min_leg_price', 'max_leg_price', 'max_mid',
            'stable_3h_tol', 'max_no_spread', 'nontoxic', 'fav_size', 'fav_size_min',
            'exclude_threshold',
            'premium_size', 'premium_size_min',
            'max_quotes', 'max_exposure', 'ladder', 'fav_improve_frac', 'improve',
            'book_keep',
            'pair_complete_at_cap')
    print("effective shadow.CFG:", {k: shadow.CFG.get(k) for k in keys})
    intents = intents_from(quotes, tick, ladder=shadow.CFG.get('ladder', 0),
                           budget=shadow.CFG.get('max_exposure'))
    bad = [i for i in intents
           if i['price'] <= 0 or i['price'] >= 1
           or i['size'] < CFG.get('min_size', 5)
           or abs(round(i['price'] / i['tick']) * i['tick'] - i['price']) > 1e-6]
    print(f"highest_only={HIGHEST_ONLY}  universe_conditions={len(tok)}  "
          f"books={len(books)}  quotes={len(quotes)}  intents={len(intents)}  "
          f"off_grid_or_undersized={len(bad)}")
    for i in intents[:5]:
        print(f"  {i['leg']:<3} {i['price']:.3f} x {i['size']:g}  {i['cond'][:12]}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true', help='connectivity + market reads only')
    ap.add_argument('--sign-check', action='store_true',
                    help='sign one real weather order and cross-check the format (sends nothing)')
    ap.add_argument('--preflight', action='store_true',
                    help='read-only GO/NO-GO readiness check (approvals/gasless/balance); places nothing')
    ap.add_argument('--probe-order', action='store_true',
                    help='place ONE tiny far-from-mid post-only order, confirm /order accepts it, cancel it')
    ap.add_argument('--live', action='store_true')
    ap.add_argument('--confirm-live', action='store_true')
    ap.add_argument('--merge', action='store_true', help='also merge complete sets')
    ap.add_argument('--redeem', action='store_true', help='also redeem resolved (winning) positions')
    ap.add_argument('--loop', action='store_true', help='run continuously')
    ap.add_argument('--interval', type=int, default=90)
    ap.add_argument('--minutes', type=float, default=1440)
    ap.add_argument('--highest-only', action='store_true',
                    help='quote only highest-temperature markets (live profile)')
    ap.add_argument('--max-exposure', type=float, default=None,
                    help='override global notional cap (e.g. 8000)')
    ap.add_argument('--size', type=float, default=None,
                    help='override max quote size in shares (e.g. 5)')
    ap.add_argument('--max-spread', type=float, default=None,
                    help='only quote buckets with bid-ask spread <= this')
    ap.add_argument('--min-edge', type=float, default=None,
                    help='override minimum locked pair edge')
    ap.add_argument('--fav-improve-frac', type=float, default=None,
                    help='bid the >0.5 leg this fraction of the way to mid')
    ap.add_argument('--min-p-side', type=float, default=None,
                    help='C11 dead-leg filter: skip legs the model puts within '
                         'this distance of 0/1 (e.g. 0.08)')
    ap.add_argument('--fav-size', type=float, default=None,
                    help='C10: quote size for the leg priced >= fav-size-min (e.g. 10)')
    ap.add_argument('--fav-size-min', type=float, default=None,
                    help='C16: price floor for fav-size (default 0.90; 0.70 also '
                         'sizes up the profitable 0.7-0.9 NO insurance leg)')
    ap.add_argument('--premium-size', type=float, default=None,
                    help='cap INITIATION size at/above --premium-size-min; '
                         'long-horizon data supports 0.80-0.90 > 0.90-0.95')
    ap.add_argument('--premium-size-min', type=float, default=None,
                    help='price floor for --premium-size (default 0.90)')
    ap.add_argument('--improve', type=int, default=None,
                    help='C17: ticks to improve the touch (default 1); 0=join')
    ap.add_argument('--ladder', type=int, default=0,
                    help='extra deeper price levels per quote (each level uses '
                         'the same size; 0=off, 3=shadow main candidate)')
    ap.add_argument('--book-keep', type=float, default=300,
                    help='maximum age in seconds for a book to remain quotable '
                         '(default 300; live tape refreshes every ~120s)')
    ap.add_argument('--max-yes-mid', type=float, default=None,
                    help='C12: never quote buckets with YES mid above this (e.g. 0.7)')
    ap.add_argument('--max-quotes', type=int, default=None,
                    help='C20: max buckets quoted per cycle (default 250)')
    ap.add_argument('--min-yes-mid', type=float, default=None,
                    help='C14: never initiate YES below this YES mid (e.g. 0.10); '
                         'pair completion is still allowed')
    ap.add_argument('--min-leg-price', type=float, default=None,
                    help='C19: never initiate a leg below this price (e.g. 0.60); '
                         'pair completion is still allowed')
    ap.add_argument('--max-leg-price', type=float, default=None,
                    help='C33: never initiate a leg above this price (e.g. 0.95); '
                         '0.95-1.00 only earns +2.67c/sh vs +6.10c at 0.90-0.95')
    ap.add_argument('--stable-3h', type=float, default=None,
                    help='C37: only initiate when |NO mid now - NO mid 3h ago| <= this '
                         '(e.g. 0.01); requires 3h warm-up')
    ap.add_argument('--max-no-spread', type=float, default=None,
                    help='C37: skip buckets whose NO bid-ask spread exceeds this '
                         '(e.g. 0.02)')
    ap.add_argument('--nontoxic', action='store_true',
                    help='C38: skip favorites whose NO mid rose >2c in 1h, rose >5c '
                         'in 3h, or fell >5c in 3h (needs 3h warm-up)')
    ap.add_argument('--exclude-threshold', action='store_true',
                    help='skip or-higher/or-below temperature buckets; exact and '
                         'between-range buckets remain eligible')
    ap.add_argument('--pair-complete-at-cap', action='store_true',
                    help='C24: price a held-leg completion at the highest maker '
                         'price that still locks min_edge')
    ap.add_argument('--show-config', action='store_true',
                    help='print the effective quote config and exit (offline)')
    a = ap.parse_args(argv)
    apply_config(a)
    if a.show_config:
        show_config()
        return

    live = a.live and a.confirm_live
    if a.probe_order and live:
        print('REFUSED: live --probe-order is disabled until it has a dedicated '
              'one-shot authorization and durable ledger protocol; no order was sent')
        raise SystemExit(2)
    if live and not (a.probe_order or a.check or a.preflight or a.sign_check):
        print("REFUSED: the legacy single-sleeve live strategy is disabled; "
              "use live_combined.py --profile cap1000_atcap3c after its "
              "forward gate passes")
        raise SystemExit(2)
    if live:
        require_live_unlocked()
    if a.sign_check:
        cmd_sign_check(None)
        return
    if a.probe_order:
        c = build_client(live)
        print(f"client mode: {'LIVE' if live else 'read-only'}")
        cmd_probe_order(c, live)
        return
    if a.preflight:
        key = _env_private_key()
        if not key:
            print("--preflight needs PRIVATE_KEY or POLYMARKET_PRIVATE_KEY "
                  "(it checks YOUR account; nothing is sent)")
            return
        try:
            c = build_client(True)
        except SystemExit as e:
            print("preflight:", e)
            return
        except Exception as e:
            print("preflight: client creation FAILED:", type(e).__name__, str(e)[:200])
            return
        cmd_preflight(c)
        return
    c = build_client(live)
    print(f"client mode: {'LIVE' if live else 'read-only'}   host={HOST}")

    if a.check:
        if not cmd_check(c, live):
            raise SystemExit(2)
        return

    if not a.loop:
        st = load_state()
        try:
            run_cycle(c, live, st, do_merge=a.merge, do_redeem=a.redeem)
        finally:
            save_state(st)
        if not live:
            print("\nDRY RUN: nothing signed or sent.  Add --live --confirm-live to trade.")
        return

    st = load_state()
    t_end = time.time() + a.minutes * 60
    while time.time() < t_end:
        t0 = time.time()
        try:
            run_cycle(c, live, st, do_merge=a.merge, do_redeem=a.redeem)
        except Exception as e:
            print("cycle error:", type(e).__name__, str(e)[:160])
        finally:
            save_state(st)
        dt = time.time() - t0
        if dt < a.interval:
            time.sleep(a.interval - dt)


if __name__ == '__main__':
    main()
