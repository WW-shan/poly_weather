#!/usr/bin/env python3
"""Live execution layer (real orders on Polymarket CLOB) -- CTF Exchange v2.

SAFETY
------
* Default mode is `--dry-run`: it builds the exact order intents and prints
  them; it never signs or sends anything.
* `--live` additionally requires `--confirm-live` AND the env var PRIVATE_KEY
  (+ optional POLY_FUNDER for a proxy/deposit wallet).  Without them it refuses.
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
import os, sys, json, math, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ctf                 # CTF/NegRiskAdapter constants + wcol position ids
import exchange_v2 as x2   # independent on-chain-verified v2 order reference
import pmlib               # unique-tmp atomic JSON writes

HOST = "https://clob.polymarket.com"
DATA_API = "https://data-api.polymarket.com"
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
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
def build_client(live):
    """PublicClient for read-only; SecureClient (official SDK) for trading."""
    from polymarket import PublicClient, SecureClient
    if not live:
        return PublicClient()
    key = os.environ.get('PRIVATE_KEY')
    if not key:
        raise SystemExit("refusing to go live: set PRIVATE_KEY")
    wallet = os.environ.get('POLY_FUNDER') or None
    if not wallet:
        # SDK default = the signer's DEPOSIT wallet, which triggers a
        # deployment (`_ensure_wallet_ready`) needing a Builder/Relayer key -- the
        # standard Polymarket web account is a POLY_PROXY wallet instead.  Derive
        # that (same path `--sign-check` exercises) and say so loudly.
        try:
            from eth_account import Account
            from polymarket._internal.wallet import derive_proxy_wallet_address
            from polymarket._internal.environment import get_environment_config
            from polymarket.environments import PRODUCTION
            wallet = derive_proxy_wallet_address(
                Account.from_key(key).address,
                get_environment_config(PRODUCTION).wallet_derivation)
            print(f"POLY_FUNDER not set -> using derived POLY_PROXY wallet {wallet}")
            print("  (set POLY_FUNDER explicitly if your funds live on another wallet)")
        except Exception as e:
            print("POLY_FUNDER not set and proxy derivation failed:",
                  type(e).__name__, str(e)[:120])
    return SecureClient.create(private_key=key, wallet=wallet)


def _funder(client):
    """The wallet whose positions/fills we trade.

    Prefer an explicit POLY_FUNDER (the proxy/deposit wallet), else the wallet
    the client authenticated as (`client.wallet`), else the raw signer EOA.
    Using the signer EOA would be WRONG for a deposit/proxy wallet: positions
    live on the wallet, not on the EOA that controls it.
    """
    return (os.environ.get('POLY_FUNDER')
            or getattr(client, 'wallet', None)
            or getattr(client, 'signer', None))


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


def fetch_positions(client, user=None, page_size=100):
    """Open positions for `user` (SDK paginator -> items).

    Quote inventory must exclude resolved/redeemable history.  The paper desk
    zeros a position as soon as settlement is booked; including a REDEEMABLE
    row here would keep quoting a dead market and overstate inventory until the
    next on-chain redeem.  Mergeable positions are still reported as OPEN, so
    they remain available to the merge path.
    """
    return sdk_items(client.list_positions(user=user, status='OPEN',
                                           page_size=page_size))


def _g(row, *names, default=None):
    """Field access that works for both SDK models and plain dicts."""
    for n in names:
        if isinstance(row, dict):
            if n in row:
                return row[n]
        elif hasattr(row, n):
            return getattr(row, n)
    return default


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


def inventory_from_positions(rows):
    """Position rows -> {cond: dict(yes,no,yes_cost,no_cost)} for quote_engine.

    Accepts SDK Position models or plain dicts (condition_id/conditionId,
    current_size/size, avg_price/avgPrice).
    """
    inv = {}
    for r in rows:
        cond = _g(r, 'condition_id', 'conditionId')
        oc = str(_g(r, 'outcome', default='') or '').lower()
        try:
            sz = float(_g(r, 'current_size', 'size', default=0) or 0)
            avg = float(_g(r, 'avg_price', 'avgPrice', default=0) or 0)
        except Exception:
            continue
        if not cond or oc not in ('yes', 'no') or sz <= 0:
            continue
        p = inv.setdefault(cond, dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
        p[oc] += sz
        p[oc + '_cost'] += sz * avg
    return inv


# ---------------------------------------------------------------- quotes
def load_ctx():
    import shadow
    books_new, _ = shadow.tail_jsonl('data/tape/books.jsonl', 0)
    books = shadow.latest_books(books_new, {'_books_last': {}},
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
            return int(x.timestamp())
        s = str(x).replace('Z', '+00:00')
        return int(_dt.datetime.fromisoformat(s).timestamp())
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


def detect_new_fills(client, st, advance=True, return_pending=False):
    """New, on-chain-confirmed maker fills since the last cycle.

    The CLOB account-trades feed is not a final-fill feed: ``MATCHED``,
    ``MATCHED_NOT_BROADCASTED``, ``MINED`` and ``RETRYING`` are still
    non-terminal, and only ``CONFIRMED`` may be booked as a fill.  Treating a
    matched-but-not-broadcasted row as final can cancel the opposite quote and
    leave the desk with a ghost position if settlement later reverts.

    A non-terminal row holds the timestamp cursor back, even when a newer row
    is already confirmed, so an older trade that confirms out of order is not
    lost.  ``FAILED`` is terminal and is skipped without being booked.
    Legacy clients/tests that omit ``status`` keep the old confirmed behavior;
    an unknown explicit status fails closed instead of guessing.

    With ``return_pending=True`` the result is ``(fills, pending)``.  Callers
    should cancel the opposite quote for both lists immediately, but only the
    confirmed list may be booked.  Cancelling on a pending trade is safe: if
    that match later reverts, the next cycle can re-quote.

    `advance=False` leaves the cursor untouched so the caller can move it only
    AFTER every protective cancel succeeded -- advancing first would silently
    drop the §36 cancel if the process died mid-cycle.
    """
    since = st.get('last_trade_ts', 0)
    out, newest = [], since
    pending_ts = []
    pending = []
    seen = {tuple(k) if isinstance(k, list) else k
            for k in (st.get('seen_trade_keys') or [])}
    pending_keys = []
    try:
        # SDK returns a Paginator whose __iter__ yields Page objects -- unwrap
        # to items, else NO fill is ever seen and §36 (cancel the opposite leg)
        # silently never fires.
        trades = sdk_items(client.list_account_trades())
    except Exception as e:
        print("  list_account_trades error:", type(e).__name__, str(e)[:120])
        # Returning [] here is indistinguishable from "no new fills" and would
        # let the desk keep resting quotes after an unknown fill history.  The
        # caller must skip placement and retry the whole cycle.
        raise RuntimeError('account-trades listing failed; fill state is unknown') from e
    for t in trades:
        mt = _ts(_g(t, 'matched_at', 'match_time', 'created_at'))
        if mt <= 0:
            raise ValueError('account trade has no usable timestamp')
        status = _trade_status(t)
        if status is None or status == _FILL_CONFIRMED:
            pass
        elif status == _FILL_FAILED:
            newest = max(newest, mt)
            continue
        elif status in _FILL_PENDING:
            pending_ts.append(mt)
            pending.append(t)
            continue
        else:
            raise ValueError(f'unknown account trade status {status!r}')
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
        return out, pending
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


def cancel_opposite(client, tok, fill, pmap=None):
    """On a fill for one leg, cancel every resting order on the OTHER leg of the
    same condition -- so a stale opposite quote can never complete a pair > $1
    (the live half of the §36 invariant).

    Resolution order:
      1. `pmap` / universe pair map  -> cancel by that exact token id;
      2. fallback: the CLOB gives every order AND trade a `condition_id`, so we
         can still find the market's other leg even when it dropped out of the
         universe (the §60.6 hazard, now on the fill side).
    Returns 1 = protected, 0 = nothing to protect, -1 = NOT protected.
    """
    asset = str(_g(fill, 'asset_id', 'asset', default='') or '')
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
            n, fails = cancel_result(client.cancel_market_orders(token_id=other))
            if fails:
                print(f"  fill {asset[:12]} -> opposite-leg cancel REFUSED for "
                      f"{len(fails)} order(s): {list(fails.values())[:2]}")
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
        orders = [o for o in sdk_items(client.list_open_orders())
                  if str(_g(o, 'condition_id', 'conditionId', default='')) == str(cond)]
    except Exception as e:
        print("  cancel_opposite: list_open_orders failed:", type(e).__name__, str(e)[:120])
        return -1
    if not orders:
        return 0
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


def _remaining(o):
    """Shares still resting on an open order.

    The SDK's OpenOrder carries ``original_size`` and ``size_matched``; a
    partial fill leaves ``remaining = original - matched``.  Older fakes may
    carry ``remaining_size`` or ``size`` directly.
    """
    v = getattr(o, 'remaining_size', None)
    if v is not None:
        try:
            return max(0.0, float(v))
        except (TypeError, ValueError):
            pass
    orig = getattr(o, 'original_size', None)
    matched = getattr(o, 'size_matched', None)
    if orig is not None:
        try:
            return max(0.0, float(orig) - float(matched or 0))
        except (TypeError, ValueError):
            pass
    # Older clients expose only `size`; in that shape it IS the remainder.
    v = getattr(o, 'size', None)
    if v is not None:
        try:
            return max(0.0, float(v))
        except (TypeError, ValueError):
            pass
    return 0.0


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


def reconcile(client, intents, live, managed=None, preserve_partial=False,
              quote_meta=None):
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
    try:
        open_orders = sdk_items(client.list_open_orders())
    except Exception as e:
        print("  list_open_orders error:", str(e)[:120])
        # Treat the listing as UNKNOWN, not empty.  Assuming empty would place
        # a second copy of every quote while the old orders may still be live.
        print("  placement skipped: open-order state is unknown")
        return 0
    want = {_order_key(i): float(i['size']) for i in intents}
    min_size = float(CFG.get('min_size', 5) or 5)

    stale = [o for o in open_orders
             if (managed is None or str(o.asset_id) in managed)
             and _order_key(o) not in want]
    # Remaining size per wanted quote (stale orders are being cancelled, so they
    # must not count toward the desired size).
    have, by_key = {}, {}
    for o in open_orders:
        k = _order_key(o)
        if k in want:
            have[k] = have.get(k, 0.0) + _remaining(o)
            by_key.setdefault(k, []).append(o)

    to_cancel = list(stale)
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

    unidentified = [o for o in to_cancel if not getattr(o, 'id', None)]
    if unidentified:
        print('  placement skipped: an order to cancel has no id')
        return 0

    # De-duplicate cancellations by order id.
    seen_ids, cancel_ids = set(), []
    for o in to_cancel:
        oid = getattr(o, 'id', None)
        if oid is not None and oid not in seen_ids:
            seen_ids.add(oid); cancel_ids.append(oid)
    cancel_failed = False
    if cancel_ids:
        try:
            n, fails = cancel_result(client.cancel_orders(order_ids=cancel_ids),
                                     expected=cancel_ids)
            note = f"; {len(fails)} REFUSED ({list(fails.values())[:2]})" if fails else ""
            print(f"  cancelled {n}/{len(cancel_ids)} orders{note}")
            cancel_failed = bool(fails) or n < len(cancel_ids)
        except Exception as e:
            print("  cancel error:", str(e)[:120])
            cancel_failed = True
    if cancel_failed:
        # Never place a new order while an old one may still be resting: that is
        # exactly how a desk can exceed its budget or shared event cap.  Leave
        # the target set unchanged and retry on the next cycle.
        print("  placement skipped: cancellation was not fully confirmed")
        return 0

    placed = 0
    for it, size in to_place:
        try:
            r = client.place_limit_order(asset_id=str(it['token']), price=it['price'],
                                         size=size, side='BUY', post_only=True)
            if not getattr(r, 'ok', False):
                code = getattr(r, 'code', '?')
                msg = str(getattr(r, 'message', '') or '')[:90]
                print(f"  REJECTED {str(it['token'])[:12]} @{it['price']}: {code} {msg}")
                continue
            placed += 1
        except Exception as e:
            print("  order error:", type(e).__name__, str(e)[:140])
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
        inv = inventory_from_positions(fetch_positions(client, user=_funder(client)))
    else:
        import shadow
        inv = shadow.load_state()['positions']
    quotes, tok = target_quotes(inv, ctx, st)
    inv_cost = sum(p['yes_cost'] + p['no_cost'] for p in inv.values())
    budget = max(0.0, float(CFG.get('max_exposure', 0.0)) - inv_cost)
    intents = intents_from(quotes, ctx[3], ladder=CFG.get('ladder', 0),
                           budget=budget)
    managed = set()
    for _cond, _t in (tok or {}).items():
        if _cond == '_end' or not _t:
            continue
        managed.add(str(_t[0])); managed.add(str(_t[1]))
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
    placed = reconcile(client, intents, live, managed=managed)
    if do_merge:
        if live:
            merge_complete_sets(client, inv)
        else:
            try:
                wconds = mergeable_conditions(client)
            except Exception:
                wconds = None
            print_merge_plan(inv, conds=wconds)
    if do_redeem:
        redeem_resolved(client, dry=not live)
    return intents


# ---------------------------------------------------------------- on-chain ops
def mergeable_conditions(client, user=None):
    """Conditions with live complementary pairs, per the exchange's own view.

    `status='MERGEABLE'` is the SDK/data-api filter for "live complementary
    pairs the wallet can merge back to collateral" -- i.e. exactly the set a
    merge should target, without us having to trust local float inventory.
    """
    user = user or _funder(client)
    conds = []
    for p in sdk_items(client.list_positions(user=user, status='MERGEABLE',
                                             page_size=100)):
        c = _g(p, 'condition_id', 'conditionId')
        if c:
            conds.append(str(c))
    return list(dict.fromkeys(conds))


def cancel_orders_for_conditions(client, conditions):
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
        open_orders = sdk_items(client.list_open_orders())
    except Exception as e:
        print("merge: pre-merge open-order listing failed:",
              type(e).__name__, str(e)[:120])
        return 0, False
    orders = []
    for o in open_orders:
        cond = _g(o, 'condition_id', 'conditionId')
        if cond is None or not str(cond):
            print("merge: open order has no condition id; cannot prove it is "
                  "outside the merge set; NOT merging")
            return 0, False
        if str(cond).lower() in want:
            orders.append(o)
    if not orders:
        return 0, True
    order_ids = []
    for o in orders:
        oid = _g(o, 'id', 'order_id')
        if not oid:
            print("merge: pre-merge cancel has an order without id; NOT merging")
            return 0, False
        order_ids.append(str(oid))
    try:
        n, fails = cancel_result(client.cancel_orders(order_ids=order_ids),
                                 expected=order_ids)
    except Exception as e:
        print("merge: pre-merge cancel error:", type(e).__name__, str(e)[:120])
        return 0, False
    if fails or n < len(order_ids):
        print(f"merge: pre-merge cancel not confirmed ({n}/{len(order_ids)}; "
              f"{list(fails.values())[:2]}); NOT merging")
        return n, False
    print(f"merge: cancelled {n} resting order(s) on {len(want)} condition(s)")
    return n, True


def merge_complete_sets(client, inv=None, cancel_first=False):
    """Merge complementary pairs (1 Yes + 1 No -> collateral) via the SDK.

    The SDK resolves the right path per market (weather markets are neg-risk, so
    positions are wcol-collateralised and must go through the NegRiskAdapter).
    Payout is USDC -- to keep trading you must ramp USDC back to pUSD.

    Two live-only hazards this avoids:
      * amounts are `"max"`, resolved by the SDK from ON-CHAIN ERC-1155 balances.
        A stale local inventory can therefore never produce the
        "Requested merge amount ... exceeds the maximum mergeable amount" error.
      * one call per condition, so a single reverting condition cannot sink the
        whole batch (the batch API builds ONE relayer tx from all calls).
    """
    cands = []
    try:
        cands = mergeable_conditions(client)
    except Exception as e:
        print("merge: MERGEABLE listing failed:", type(e).__name__, str(e)[:120])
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
    if cancel_first:
        _n_cancelled, confirmed = cancel_orders_for_conditions(client, cands)
        if not confirmed:
            print("merge: pre-merge cancellation was not confirmed; retry next cycle")
            return 0
    n = 0
    for cond in cands:
        try:
            h = client.merge_multiple_positions(
                positions=[{"condition_id": cond, "amount": "max"}])
            print(f"merge {cond[:14]} -> tx {getattr(h, 'transaction_hash', h)}")
            wait = getattr(h, 'wait', None)
            if wait:
                wait()
            n += 1
        except Exception as e:
            print(f"merge error {cond[:14]}:", type(e).__name__, str(e)[:160])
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


def redeem_resolved(client, user=None, dry=False):
    """Redeem resolved (winning) positions.  data-api marks them `redeemable`;
    the SDK routes neg-risk redemptions through the adapter.

    `dry=True` only PRINTS the plan (works with a read-only PublicClient).
    """
    user = user or _funder(client)
    if not user:
        print("redeem plan (dry): set POLY_FUNDER to rehearse against your wallet"
              if dry else "redeem: no wallet known (set POLY_FUNDER)")
        return 0
    due = []
    try:
        rows = sdk_items(client.list_positions(user=user, status='REDEEMABLE',
                                               page_size=100))
    except Exception as e:
        print("redeem: listing failed:", type(e).__name__, str(e)[:140])
        return 0
    for p in rows:
        try:
            v = float(getattr(p, 'current_value', 0) or 0)
        except Exception:
            v = 0.0
        cond = _g(p, 'condition_id', 'conditionId')
        if v > 0.05 and cond:
            due.append((str(cond), v))
    # Deduplicate by condition, not by (condition, value): the positions feed
    # can return multiple rows for one condition (e.g. YES and NO), and a
    # second redeem of the same condition is a duplicate on-chain call.
    by_cond = {}
    for cond, value in due:
        by_cond[cond] = max(by_cond.get(cond, 0.0), value)
    due = list(by_cond.items())
    if not due:
        print("redeem: nothing redeemable")
        return 0
    if dry:
        tot = sum(v for _, v in due)
        print(f"redeem plan (dry): {len(due)} resolved positions, ~${tot:.2f} value")
        for cond, v in due[:8]:
            print(f"  {cond[:14]}  ${v:.2f}")
        return 0
    n = 0
    for cond, _v in due:
        try:
            h = client.redeem_positions(condition_id=cond)
            print(f"redeem {cond[:14]} -> tx {getattr(h, 'transaction_hash', h)}")
            wait = getattr(h, 'wait', None)
            if wait:
                wait()
            n += 1
        except Exception as e:
            print(f"redeem error {cond[:14]}:", type(e).__name__, str(e)[:160])
    return n


# ---------------------------------------------------------------- CLI
def cmd_check(client, live=False):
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


def cmd_probe_order(client, live):
    """Smallest possible end-to-end test of the v2 order body against /order.

    Picks one real weather token, computes a price FAR below the best bid (so a
    post-only BUY can never cross/fill), places a minimum-size order, confirms
    the CLOB ACCEPTED it, then cancels it.  This is the one link that cannot be
    proven offline: that the live /order endpoint accepts our CTF-Exchange-v2
    signed order.  Risk ~ 0 (never crosses, immediately cancelled).
    """
    import math
    books, tok, vol, tick, pys = load_ctx()
    cand = None
    for cond, b in books.items():
        t = tok.get(cond)
        if not t:
            continue
        yb, ya = b.get('yes_bid'), b.get('yes_ask')
        if yb and ya and ya > yb:
            cand = (cond, b, t)
            break
    if not cand:
        print("probe-order: no two-sided weather book found")
        return False
    cond, b, t = cand
    asset = str(t[0])
    tickv = float(b.get('tick') or (tick or {}).get(cond) or CFG['tick'])
    price = math.floor((float(b['yes_bid']) - 3 * tickv) / tickv) * tickv
    price = round(price, 6)
    if price < tickv:
        price = tickv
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
                    for o in sdk_items(client.list_open_orders()))
        print("  order visible in open orders:", found)
    except Exception as e:
        print("  (list_open_orders:", type(e).__name__, ")")
    try:
        if oid:
            client.cancel_order(order_id=str(oid))
            print("  cancelled probe order", oid)
    except Exception as e:
        print("  WARN: could not cancel probe order:", type(e).__name__, str(e)[:120])
    return True


def cmd_preflight(client):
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
            row(label, "ok" if good else ("RPC ?" if good is None else "MISSING"),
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

    try:
        ba = client.get_balance_allowance(asset_type='COLLATERAL')
        raw = float(_g(ba, 'balance', default=0) or 0)
        row("collateral (pUSD)", f"{raw/1e6:,.2f}  (raw {raw:g})", raw > 0)
        if raw <= 0:
            print("        -> fix: ramp USDC -> pUSD on polymarket.com (pUSD cannot be")
            print("           wrapped by users; the WRAPPER_ROLE is Polymarket's).")
    except Exception as e:
        row("collateral (pUSD)", f"ERROR {type(e).__name__}: {str(e)[:80]}", False)

    try:
        tok = str(json.load(open('data/tape/universe.json'))[0]['yes'])
        ba = client.get_balance_allowance(asset_type='CONDITIONAL', token_id=tok)
        raw = float(_g(ba, 'balance', default=0) or 0)
        print(f"  {'sample cond bal':<18}: {raw/1e6:,.4f} sh  ({tok[:14]})")
    except Exception as e:
        print("  sample cond bal   : ERROR", type(e).__name__, str(e)[:80])

    try:
        print(f"  {'open orders':<18}: {len(sdk_items(client.list_open_orders()))}")
    except Exception as e:
        print("  open orders       : ERROR", type(e).__name__, str(e)[:80])
    try:
        print(f"  {'positions':<18}: {len(sdk_items(client.list_positions(user=_funder(client))))}")
    except Exception as e:
        print("  positions         : ERROR", type(e).__name__, str(e)[:80])

    # settlement side: what this wallet could reclaim right now (read-only)
    for label, status in (("mergeable pairs", 'MERGEABLE'), ("redeemable", 'REDEEMABLE')):
        try:
            rows = sdk_items(client.list_positions(user=_funder(client), status=status,
                                                   page_size=100))
            tot = 0.0
            for r in rows:
                try:
                    tot += float(getattr(r, 'current_value', 0) or 0)
                except Exception:
                    pass
            print(f"  {label:<18}: {len(rows)} rows, ~${tot:,.2f} reclaimable")
        except Exception as e:
            print(f"  {label:<18}: ERROR", type(e).__name__, str(e)[:80])

    print("=== VERDICT:",
          "READY to place post-only maker orders" if ok
          else "NOT READY -- resolve the ACTION NEEDED items above", "===")
    return ok


def cmd_sign_check(client):
    """Sign one real weather order with the SDK and cross-check it against the
    independent, on-chain-verified reference in scripts/exchange_v2.py."""
    key = os.environ.get('PRIVATE_KEY')
    if not key:
        print("--sign-check needs PRIVATE_KEY (any throwaway key; nothing is sent)")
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
    if live and not (a.probe_order or a.check or a.preflight or a.sign_check):
        print("REFUSED: the legacy single-sleeve live strategy is disabled; "
              "use live_combined.py --profile b after its forward gates pass")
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
        key = os.environ.get('PRIVATE_KEY')
        if not key:
            print("--preflight needs PRIVATE_KEY (it checks YOUR account; nothing is sent)")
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
        cmd_check(c, live)
        return

    if not a.loop:
        run_cycle(c, live, load_state(), do_merge=a.merge, do_redeem=a.redeem)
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
        save_state(st)
        dt = time.time() - t0
        if dt < a.interval:
            time.sleep(a.interval - dt)


if __name__ == '__main__':
    main()
