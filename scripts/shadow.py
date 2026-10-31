#!/usr/bin/env python3
"""Shadow (paper) desk: run the merge-making strategy against the live tape.

Every cycle:
  1. refresh quotes from the latest recorded book snapshot
     (quote_engine + weather p_yes gating: never quote the losing side)
  2. cancel/replace: close the previous quote intervals, open new ones
  3. replay freshly arrived prints (gt.jsonl sweeps + trades.jsonl head feed)
     against every order interval that was active at the print's timestamp
        direct      print SELL T  @ p  fills our bid on T     if p <= y
        complement  print BUY  T' @ p  fills our bid on T     if p >= 1 - y
  4. merge any complete pairs (1 Yes + 1 No -> $1), book realized P&L
  5. settle positions in markets that have closed (gamma outcomePrices)
  6. persist state + append events, print a heartbeat line

State:  data/shadow/state.json      orders, positions, offsets, pnl
Events: data/shadow/events.jsonl    fills / merges / settles
Heartbeat: data/shadow/heartbeat.txt

Honest limitations (documented): queue position at our price is ignored
(assume fill), and our replacement cadence (one cycle) differs from a real
desk's re-quoting behaviour.
"""
import sys, os, json, re, time, glob, argparse, signal, random, math, shutil, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from quote_engine import quote_bucket
from weather import WDIR as WDIR_
import pmlib
import book_tape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
QUOTE_AUDIT_GENESIS_SHA256 = hashlib.sha256(b'').hexdigest()
SHADOW = 'data/shadow'
os.makedirs(SHADOW, exist_ok=True)
_STATE_LOCK = None
# C1 step 2: the same desk loop can run a NON-weather universe (its own tape
# files, no weather gate).  Defaults reproduce the weather behaviour exactly.
BOOKS_FILE = 'data/tape/books.jsonl'
EMPTY_BOOKS_FILE = 'data/tape/books_empty.jsonl'
PRINTS_FILES = ['data/tape/gt.jsonl', 'data/tape/trades.jsonl']
UNI_FILE = 'data/tape/universe.json'
GATE = True
PREWARM_PATH = 'data/state/prewarm_mid_hist.json'
# The stable-3h gate samples now-3h.  A prewarm whose newest point is already
# older than ~3h cannot satisfy that gate; the old 6h acceptance silently
# loaded an unusable file and suppressed every q-sleeve quote after a restart.
# Leave 30 minutes of margin for the 10-minute sampling step and the gate's
# 900-second matching tolerance.
PREWARM_MAX_AGE = 2.5 * 3600


def build_size_map(max_rew):
    """cond -> rewardsMinSize for live pools inside the arm's cap range.
    Rebuilt hourly by the reward-size arm so pool-list drift cannot silently
    push its quotes below the cutoff (findings §95, 7.5% miss observed)."""
    from rewards_yield import load_reward_meta
    meta = load_reward_meta()
    return {c: int(m['rew_min']) for c, m in meta.items()
            if m.get('active') and m.get('daily', 0) > 0 and 5 <= m['rew_min'] <= max_rew}


def amap_paths():
    """Paths for the asset->(cond,leg) map.  MUST include the arm's own
    universe: the periodic refresh every 10 cycles used to call asset_map()
    with defaults only, silently dropping non-weather tokens from the map
    after cycle 10 (found 2026-10-17: 16 qualifying prints, 0 fills)."""
    return (UNI_FILE, 'data/tape/universe.json', 'data/tape/universe_hist.jsonl')
STOP = False
signal.signal(signal.SIGINT, lambda *a: globals().__setitem__('STOP', True))

CFG = dict(size=20, min_size=5, min_edge=0.01, tick=0.001, improve=1,
           min_vol24=25, max_spread=0.15, mid_tol=0.02,
           min_p_side=0.02, max_quotes=250, max_exposure=2000.0,
           max_event_exposure=None,
           ladder=0, ladder_budget=False,
           min_hours_to_end=None, max_hours_to_end=None,
           mid_size=None, mid_hours_lo=9.0, mid_hours_hi=12.0,
           min_leg_price=None, max_leg_price=None,
           stable_3h_tol=None, max_no_spread=None,
           premium_max_hours=None,
           nontoxic=False,
           exclude_threshold=False,
           hedge_yes=False,
           hedge_yes_max_no=None,
           pair_complete_at_cap=False,
           flatten_naked=False, flatten_min=1.0, flatten_max_loss_frac=None,
           flatten_grace=900, flatten_max_entry=None,
           complete_naked=False, complete_min_edge=None,
           queue=False, queue_mult=1.0, sticky=False,
           max_touch_depth=None)

_END_EPOCH = {}


def end_epoch(iso):
    """ISO endDate -> epoch, cached (called for every bucket every cycle)."""
    from pmlib import utc_epoch
    e = _END_EPOCH.get(iso)
    if e is None:
        e = utc_epoch(iso) or 0.0
        _END_EPOCH[iso] = e
    return e


def print_sweep_key(p):
    """Identity of one taker sweep for paper fill matching.

    A wallet can produce several tape rows in one second when its order sweeps
    multiple price levels.  Those rows are ONE economic taker order and must
    not fill the same resting quote several times.  Different wallets are
    independent orders and must remain separate.
    """
    # The asset token is the economic identity.  Do not include `cond`: an old
    # sweeper stamped the same asset under two conditions, which made one taker
    # sweep look like two independent orders.
    return (p.get('ts'), str(p.get('asset') or p.get('cond') or ''),
            str(p.get('wallet') or '').lower(), str(p.get('side') or ''))


def collapse_prints(prints):
    """Group raw tape rows into one sweep per wallet/side/asset/second.

    The returned sweep keeps every observed level and the total size.  Fill
    matching uses the levels to subtract volume that was consumed before our
    price, instead of arbitrarily taking the first row in the tape.  A bad
    complete row is corruption, not an empty trade: fail closed rather than
    silently shrinking the replay.
    """
    groups = {}
    seen_rows = {}
    for p in prints:
        try:
            ts = float(p['ts'])
            price = float(p['price'])
            size = float(p['size'])
            asset = str(p.get('asset') or '')
            side = str(p.get('side') or '')
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'malformed tape print: {p!r}') from exc
        if (not math.isfinite(ts) or ts <= 0
                or not math.isfinite(price) or not (0.0 <= price <= 1.0)
                or not math.isfinite(size) or size <= 0
                or not asset or side not in ('BUY', 'SELL')):
            raise ValueError(f'invalid tape print: {p!r}')
        row_key = (print_sweep_key(p), round(price, 12), round(size, 12))
        prior_cond = seen_rows.get(row_key)
        if prior_cond is not None and prior_cond != p.get('cond'):
            # The same asset cannot belong to two conditions.  An old sweeper
            # wrote one trade under both; keep one copy, but preserve genuinely
            # repeated same-condition fills.
            continue
        seen_rows[row_key] = p.get('cond')
        key = print_sweep_key(p)
        g = groups.get(key)
        if g is None:
            g = groups[key] = dict(
                ts=ts, cond=p.get('cond'), wallet=p.get('wallet'),
                side=p.get('side'), asset=p.get('asset'),
                levels=[], total=0.0)
        g['levels'].append((price, size))
        g['total'] += size
    return sorted(groups.values(), key=lambda g: (
        g['ts'], str(g.get('cond') or ''), str(g.get('asset') or ''),
        str(g.get('side') or ''), str(g.get('wallet') or '')))


def as_sweep(p):
    """One raw print as a one-level sweep (the non-dedup replay path)."""
    return dict(ts=float(p['ts']), cond=p.get('cond'), wallet=p.get('wallet'),
                side=p.get('side'), asset=p.get('asset'),
                levels=[(float(p['price']), float(p['size']))],
                total=float(p['size']))


def sweep_reach(sweep, price, side, eps=1e-12):
    """Volume from ``sweep`` that can reach a quote at ``price``.

    SELL sweeps hit bids from high to low, so volume at prices above our bid
    is consumed first.  BUY sweeps hit asks from low to high; for our NO bid at
    P the synthetic YES ask is 1-P, so volume below that level is consumed
    first.  Volume exactly at our level is handled by the queue-ahead model.
    """
    total = float(sweep.get('total') or 0.0)
    levels = sweep.get('levels') or []
    if side == 'SELL':
        before = sum(sz for px, sz in levels if px > price + eps)
    else:
        threshold = 1.0 - float(price)
        before = sum(sz for px, sz in levels if px < threshold - eps)
    return max(0.0, total - before)


def price_ladder(base, tick, levels, min_price=None):
    """Quote prices from touch down to N extra levels, respecting tick floor.

    ``min_price`` is applied only when the base quote is already inside the
    validated band.  Pair-completion quotes below the band (cheap YES while
    holding NO) keep their deeper rungs; otherwise a 0.80 NO quote would
    silently ladder down to 0.77, outside the strategy that was tested.
    """
    out, seen = [], set()
    for level in range(max(0, int(levels)) + 1):
        px = round(max(float(tick), float(base) - level * float(tick)), 4)
        if (min_price is not None and float(base) >= float(min_price)
                and px < float(min_price)):
            continue
        if px in seen:
            continue
        seen.add(px)
        out.append(px)
    return out


def ladder_order_rows(quotes, tick=None, ladder=0, budget=None, hybrid=False,
                      min_leg=None):
    """Expand quote-engine output to orders, base rungs before ladder extras.

    The live desk must keep the quote engine's selected base orders first;
    deeper ladder rungs are optional size and may be skipped when the remaining
    exposure budget is exhausted.  `budget` caps total resting notional across
    every level, matching live.intents_from().
    """
    tick = tick or {}
    base, extras = [], []
    for _score, cond, yo, no in quotes:
        t = float(tick.get(cond) or 0.001)
        for leg, o in (('yes', yo), ('no', no)):
            if not o:
                continue
            levels = price_ladder(float(o['price']), t,
                                  max(0, int(ladder)) + (1 if hybrid else 0),
                                  min_price=min_leg)
            if hybrid:
                # Half size at the touch (join) and half at +1 tick
                # (improve1), then the usual deeper rungs at full size.  The
                # extra deepest rung keeps total notional equal to the
                # non-hybrid ladder.
                for px in levels[:2]:
                    base.append(dict(cond=cond, leg=leg, price=px,
                                     size=float(o['size']) / 2.0, tick=t))
                for px in levels[2:]:
                    extras.append(dict(cond=cond, leg=leg, price=px,
                                       size=float(o['size']), tick=t))
            else:
                for i, px in enumerate(levels):
                    row = dict(cond=cond, leg=leg, price=px,
                               size=float(o['size']), tick=t)
                    (base if i == 0 else extras).append(row)
    rows = base + extras
    if budget is None:
        return rows
    kept, used = [], 0.0
    for row in rows:
        cost = row['price'] * row['size']
        if used + cost > float(budget) + 1e-9:
            continue
        kept.append(row)
        used += cost
    return kept


def is_threshold_slug(slug):
    """True for 'or higher'/'or below' temperature buckets.

    These are cumulative-tail products, not the same settlement object as an
    exact or between-range bucket.  Long-horizon target clean-NO data shows a
    much weaker realized edge there, so the desk can exclude them explicitly.
    """
    s = (slug or '').lower()
    return any(x in s for x in (
        'corhigher', 'corbelow', 'forhigher', 'forbelow',
        '-or-higher', '-or-below', '-or-lower', '-or-above'))


EVENT_RE = re.compile(r'^(.*?-on-[a-z]+-\d+-\d{4})')
CITY_RE = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')


def event_key(slug):
    """City-date event key, dropping the final temperature-bucket label."""
    m = EVENT_RE.match(slug or '')
    return m.group(1) if m else (slug or '?')


def condition_event(cond, books=None, positions=None, books_last=None):
    """City-date event for a condition, using the same fallbacks everywhere."""
    b = ((books or {}).get(cond) or (books_last or {}).get(cond) or {})
    slug = b.get('slug') or ((positions or {}).get(cond) or {}).get('slug')
    return event_key(slug) if slug else cond


def event_market_meta(st, cond, pos=None, book=None):
    """Immutable market metadata embedded in every new ledger event."""
    pos = pos if isinstance(pos, dict) else ((st.get('positions') or {}).get(cond) or {})
    book = (book if isinstance(book, dict)
            else ((st.get('_books_last') or {}).get(cond) or {}))
    meta = {}
    slug = pos.get('slug') or book.get('slug')
    end = pos.get('end') or book.get('end') or (st.get('_end') or {}).get(cond)
    if slug:
        meta['slug'] = slug
    if end:
        meta['end'] = end
    return meta


def condition_city(cond, books=None, positions=None, books_last=None):
    """City key for a condition, using the same fallbacks as event grouping."""
    b = ((books or {}).get(cond) or (books_last or {}).get(cond) or {})
    slug = b.get('slug') or ((positions or {}).get(cond) or {}).get('slug')
    m = CITY_RE.search(slug or '')
    return m.group(1) if m else cond


def _cap_rows_by_group(rows, positions, group_for, max_cost, group_name,
                       min_size=5.0, size_decimals=2):
    rows = list(rows or ())
    if max_cost is None:
        return rows, []
    costs = {}
    for cond, pos in (positions or {}).items():
        group = group_for(cond)
        costs[group] = costs.get(group, 0.0) + \
            float(pos.get('yes_cost', 0.0)) + float(pos.get('no_cost', 0.0))

    kept, trimmed = [], []
    factor = 10 ** int(size_decimals)
    for row in rows:
        group = group_for(row['cond'])
        try:
            price = float(row.get('price'))
            size = float(row.get('size'))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'invalid quote row price/size: {row!r}') from exc
        if (not math.isfinite(price) or not 0.0 < price < 1.0
                or not math.isfinite(size) or size <= 0):
            raise ValueError(f'invalid quote row price/size: {row!r}')
        room = max(0.0, float(max_cost) - costs.get(group, 0.0))
        if size < float(min_size) - 1e-9:
            trimmed.append(dict(row, **{group_name: group}, room=round(room, 6),
                                reason='below_min_size'))
            continue
        cost = price * size
        if cost <= room + 1e-9:
            kept.append(row)
            costs[group] = costs.get(group, 0.0) + cost
            continue

        fit = (math.floor((room / price if price > 1e-12 else 0.0)
                          * factor + 1e-9) / factor)
        if fit >= float(min_size) - 1e-9:
            adjusted = dict(row)
            adjusted['size'] = fit
            ratio = fit / size if size > 1e-12 else 0.0
            if row.get('sleeve_sizes'):
                adjusted['sleeve_sizes'] = {
                    str(k): float(v) * ratio
                    for k, v in row['sleeve_sizes'].items()}
            kept.append(adjusted)
            costs[group] = costs.get(group, 0.0) + price * fit
            trimmed.append(dict(row, **{group_name: group}, room=round(room, 6),
                                kept_size=fit, reason='resized'))
        else:
            trimmed.append(dict(row, **{group_name: group}, room=round(room, 6),
                                reason='dropped'))
    return kept, trimmed


def cap_rows_by_event(rows, positions, books, max_event, min_size=5.0,
                      books_last=None, size_decimals=2):
    """Reserve the shared city-date cap before quotes are allowed to rest.

    The live exchange cannot enforce an event cap at fill time: two already
    resting orders can both fill before the next reconcile.  Paper must reserve
    the same room up front, otherwise its quote set (and therefore its fills)
    differ from the live executor.  Rows keep their planner order; a row that
    does not fit is trimmed to the remaining room, or dropped if the remainder
    is below the exchange minimum.

    When a merged row is trimmed, ``sleeve_sizes`` is scaled by the same ratio so
    ownership still sums to the executable size.
    """
    return _cap_rows_by_group(
        rows, positions,
        lambda cond: condition_event(cond, books, positions, books_last),
        max_event, 'event', min_size=min_size, size_decimals=size_decimals)


def cap_rows_by_city(rows, positions, books, max_city, min_size=5.0,
                     books_last=None, size_decimals=2):
    """Reserve an optional per-city exposure cap before quotes rest."""
    return _cap_rows_by_group(
        rows, positions,
        lambda cond: condition_city(cond, books, positions, books_last),
        max_city, 'city', min_size=min_size, size_decimals=size_decimals)


def residual_cost(positions):
    """Cost of the unmatched share on each condition, not the whole pair."""
    total = 0.0
    for pos in (positions or {}).values():
        if not isinstance(pos, dict):
            continue
        try:
            y = max(0.0, float(pos.get('yes') or 0.0))
            n = max(0.0, float(pos.get('no') or 0.0))
            yc = max(0.0, float(pos.get('yes_cost') or 0.0))
            nc = max(0.0, float(pos.get('no_cost') or 0.0))
        except (TypeError, ValueError, OverflowError):
            continue
        if not all(math.isfinite(v) for v in (y, n, yc, nc)):
            continue
        if y > n + 1e-12:
            total += (y - n) * (yc / y if y > 1e-12 else 0.0)
        elif n > y + 1e-12:
            total += (n - y) * (nc / n if n > 1e-12 else 0.0)
    return total


def _add_leg(state, leg, price, size):
    out = dict(state)
    out['yes'] = float(state.get('yes') or 0.0)
    out['no'] = float(state.get('no') or 0.0)
    out['yes_cost'] = float(state.get('yes_cost') or 0.0)
    out['no_cost'] = float(state.get('no_cost') or 0.0)
    out[leg] += float(size)
    out[leg + '_cost'] += float(size) * float(price)
    return out


def _residual_after(state, leg, price, size):
    return residual_cost({'candidate': _add_leg(state, leg, price, size)})


def _residual_fit(state_by_cond, cond, leg, price, size, max_residual):
    """Largest executable size that keeps total unmatched cost under cap."""
    base = dict(state_by_cond.get(cond) or {})
    before_total = residual_cost(state_by_cond)
    before_cond = _residual_after(base, leg, price, 0.0)
    def allowed(qty):
        after_total = before_total - before_cond + _residual_after(
            base, leg, price, qty)
        return after_total <= float(max_residual) + 1e-9
    after_total = before_total - before_cond + _residual_after(
        base, leg, price, size)
    if allowed(size) or after_total < before_total - 1e-9:
        return float(size), before_total
    if not allowed(0.0):
        return 0.0, before_total
    lo, hi = 0.0, float(size)
    for _ in range(40):
        mid = (lo + hi) / 2.0
        if allowed(mid):
            lo = mid
        else:
            hi = mid
    return math.floor(lo * 100.0 + 1e-9) / 100.0, before_total


def cap_rows_by_residual(rows, positions, max_residual, min_size=5.0,
                         size_decimals=2):
    """Reserve the unmatched-leg hard cap before quotes are allowed to rest.

    Held opposite legs make a completion row reduce residual; such rows pass.
    Fresh same-side rows consume the remaining room and may be trimmed or
    dropped below exchange minimum size.
    """
    rows = list(rows or ())
    if max_residual is None:
        return rows, []
    factor = 10 ** int(size_decimals)
    state = {}
    for cond, pos in (positions or {}).items():
        if isinstance(pos, dict):
            state[cond] = dict(
                yes=float(pos.get('yes') or 0.0),
                no=float(pos.get('no') or 0.0),
                yes_cost=float(pos.get('yes_cost') or 0.0),
                no_cost=float(pos.get('no_cost') or 0.0))
    kept, trimmed = [], []
    for row in rows:
        cond = row['cond']
        leg = row.get('leg')
        if leg not in ('yes', 'no'):
            raise ValueError(f'invalid residual-cap quote leg: {row!r}')
        try:
            price = float(row.get('price'))
            size = float(row.get('size'))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'invalid quote row price/size: {row!r}') from exc
        if (not math.isfinite(price) or not 0.0 < price < 1.0
                or not math.isfinite(size) or size <= 0):
            raise ValueError(f'invalid quote row price/size: {row!r}')
        before = state.get(cond) or dict(yes=0.0, no=0.0,
                                        yes_cost=0.0, no_cost=0.0)
        fit, _b = _residual_fit(
            state, cond, leg, price, size, max_residual)
        if fit >= size - 1e-9:
            kept.append(row)
            state[cond] = _add_leg(before, leg, price, size)
            continue
        fit = math.floor(fit * factor + 1e-9) / factor
        if fit >= float(min_size) - 1e-9:
            adjusted = dict(row)
            adjusted['size'] = fit
            ratio = fit / size if size > 1e-12 else 0.0
            if row.get('sleeve_sizes'):
                adjusted['sleeve_sizes'] = {
                    str(k): float(v) * ratio
                    for k, v in row['sleeve_sizes'].items()}
            kept.append(adjusted)
            state[cond] = _add_leg(before, leg, price, fit)
            trimmed.append(dict(row, residual_cap=float(max_residual),
                                kept_size=fit, reason='resized'))
        else:
            trimmed.append(dict(row, residual_cap=float(max_residual),
                                reason='dropped'))
    return kept, trimmed


def update_mid_hist(st, books, now=None, step=600, keep=4 * 3600, maxlen=24):
    """Maintain a small NO-mid history per condition for the 3h stability gate.

    Sampled every `step` seconds (default 5 min) and pruned to `keep` seconds /
    `maxlen` points.  Only the NO side is needed: the band strategy is NO-only.
    """
    now = time.time() if now is None else now
    hist = st.setdefault('_mid_hist', {})
    cutoff = now - keep
    for cond, b in books.items():
        try:
            mid = (float(b['no_bid']) + float(b['no_ask'])) / 2.0
        except Exception:
            continue
        if not math.isfinite(mid) or not (0.0 <= mid <= 1.0):
            continue
        arr = hist.setdefault(cond, [])
        if not arr or now - arr[-1][0] >= step:
            arr.append([int(now), round(mid, 4)])
        if len(arr) > maxlen:
            del arr[:-maxlen]
        if arr and arr[0][0] < cutoff:
            hist[cond] = [x for x in arr if x[0] >= cutoff]

# Settlement checks must never monopolise the quote loop.  A slow proxy can
# make each CLOB /markets call take tens of seconds; 40 serial calls then put
# the desk to sleep for >20min (observed 22:31-23:00).  Cap both the per-call
# timeout and the whole settlement pass; the due list rotates, so every market
# is still retried over subsequent cycles.
SETTLE_BUDGET = 8.0
SETTLE_FETCH_TIMEOUT = 8

# ---------------------------------------------------------------- helpers
def end_offsets(paths):
    """New arms start at EOF; replaying the full historical tape is not useful."""
    return {os.path.basename(p): (os.path.getsize(p) if os.path.exists(p) else 0)
            for p in paths}


def load_prewarm_hist(path=PREWARM_PATH, now=None):
    """Load and sanitize the prewarm NO-mid history.

    A malformed prewarm must not crash ``make_quotes`` or be treated as valid
    warm-up evidence.  Invalid conditions/points are dropped individually; an
    invalid top-level payload or a file too old for the stable-3h gate returns
    an empty history so the desk waits for live samples instead.
    """
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding='utf-8') as fh:
            payload = json.load(fh)
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    try:
        built_at = float(payload.get('built_at'))
    except (TypeError, ValueError, OverflowError):
        return {}
    now = time.time() if now is None else float(now)
    if (not math.isfinite(built_at) or built_at <= 0
            or built_at > now + 300 or now - built_at > PREWARM_MAX_AGE):
        return {}
    hist = payload.get('hist')
    if not isinstance(hist, dict):
        return {}
    clean = {}
    for cond, points in hist.items():
        if not isinstance(cond, str) or not isinstance(points, list):
            continue
        good = []
        for point in points:
            if not isinstance(point, (list, tuple)) or len(point) < 2:
                continue
            try:
                ts, mid = int(point[0]), float(point[1])
            except (TypeError, ValueError, OverflowError):
                continue
            if (ts <= 0 or not math.isfinite(mid)
                    or not (0.0 <= mid <= 1.0)):
                continue
            good.append([ts, round(mid, 4)])
        if good:
            clean[cond] = good[-24:]
    return clean


def backfill_offsets(st):
    """Ensure every configured tape has a valid byte offset.

    A legacy state may predate a newly configured print file.  Using the old
    ``offsets.get(key, 0)`` fallback would replay that file from the beginning
    on restart and could book historical prints against today's inventory.
    Missing or malformed offsets therefore start at the current EOF.
    """
    offsets = st.get('offsets')
    if not isinstance(offsets, dict):
        offsets = {}
    changed = 0
    for path in [BOOKS_FILE, EMPTY_BOOKS_FILE] + list(PRINTS_FILES):
        if not path:
            continue
        key = os.path.basename(path)
        value = offsets.get(key)
        if (not isinstance(value, int) or isinstance(value, bool) or value < 0):
            offsets[key] = os.path.getsize(path) if os.path.exists(path) else 0
            changed += 1
    st['offsets'] = offsets
    return changed


def _state_json_constant(value):
    raise ValueError(f'non-finite JSON constant {value!r}')


def _validate_state(st):
    """Reject a parseable-but-structurally-invalid paper state.

    The desk dereferences these fields every cycle.  A wrong type would either
    crash after a restart or, worse, be treated as an empty portfolio by a
    caller.  Fail closed and preserve the file for operator recovery.
    """
    if not isinstance(st, dict):
        raise ValueError('state is not an object')
    for key in ('positions', 'offsets'):
        if not isinstance(st.get(key), dict):
            raise ValueError(f'state.{key} is not an object')
    for key in ('intervals', 'processed_prints', 'recent_keys',
                'pending_prints'):
        if key == 'pending_prints' and key not in st:
            continue
        if not isinstance(st.get(key), list):
            raise ValueError(f'state.{key} is not a list')
    for p in st.get('pending_prints') or []:
        if not isinstance(p, dict) or not all(
                k in p for k in ('ts', 'asset', 'side', 'levels', 'total')):
            raise ValueError('state.pending_prints has a malformed entry')
    for key in ('cash', 'realized'):
        value = st.get(key)
        if (not isinstance(value, (int, float)) or isinstance(value, bool)
                or not math.isfinite(float(value))):
            raise ValueError(f'state.{key} is not finite')
    for cond, pos in st['positions'].items():
        if not isinstance(cond, str) or not isinstance(pos, dict):
            raise ValueError('state.positions has a non-object entry')
        for leg in ('yes', 'no', 'yes_cost', 'no_cost'):
            value = pos.get(leg, 0.0)
            if (not isinstance(value, (int, float)) or isinstance(value, bool)
                    or not math.isfinite(float(value)) or float(value) < -1e-9):
                raise ValueError(f'state.positions[{cond}].{leg} is invalid')
    for iv in st['intervals']:
        if not isinstance(iv, dict):
            raise ValueError('state.intervals has a non-object entry')
        for key in ('cond', 'leg', 'price', 'size', 'remaining', 't0'):
            if key not in iv:
                raise ValueError(f'state interval missing {key}')
        if iv.get('leg') not in ('yes', 'no'):
            raise ValueError('state interval has an invalid leg')
        for key in ('price', 'size', 'remaining'):
            value = iv.get(key)
            if (not isinstance(value, (int, float)) or isinstance(value, bool)
                    or not math.isfinite(float(value)) or float(value) < -1e-9):
                raise ValueError(f'state interval has invalid {key}')
        if iv.get('t1') is not None:
            value = iv.get('t1')
            if (not isinstance(value, (int, float)) or isinstance(value, bool)
                    or not math.isfinite(float(value))):
                raise ValueError('state interval has invalid t1')
    audit = st.get('quote_audit')
    if audit is not None:
        if (not isinstance(audit, dict)
                or isinstance(audit.get('version'), bool)
                or not isinstance(audit.get('version'), int)
                or audit.get('version') != 1):
            raise ValueError('state.quote_audit is invalid')
        for key in ('peak_quotes', 'cycles'):
            value = audit.get(key)
            if (isinstance(value, bool) or not isinstance(value, int)
                    or value < 0):
                raise ValueError(f'state.quote_audit.{key} is invalid')
        for key in ('peak_quoted_cost', 'peak_open_exposure',
                    'peak_residual_exposure', 'peak_city_cost',
                    'peak_event_cost', 'first_ts', 'last_ts'):
            value = audit.get(key)
            if (isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(float(value)) or float(value) < 0):
                raise ValueError(f'state.quote_audit.{key} is invalid')


def _preserve_corrupt_state(path):
    """Keep one forensic copy per corrupt state revision.

    The copy is keyed by the source mtime so a watchdog restart loop cannot
    fill the disk with identical ``.corrupt-*`` files.  The source itself is
    never replaced here: strict callers must keep refusing to start until an
    operator has recovered the ledger.
    """
    stamp = int(os.path.getmtime(path))
    bad = f'{path}.corrupt-{stamp}'
    if not os.path.exists(bad):
        shutil.copy2(path, bad)
    return bad


def load_state(strict=True):
    p = os.path.join(SHADOW, 'state.json')
    defaults = dict(
        cash=0.0, realized=0.0, positions={}, intervals=[],
        offsets=end_offsets([BOOKS_FILE] + list(PRINTS_FILES)),
        recent_keys=[], processed_prints=[], pending_prints=[],
        merged_sets=0.0,
        fills_count=0, cycle=0, started=time.time())
    if os.path.exists(p):
        try:
            st = pmlib.load_json_strict(p)
            if not isinstance(st, dict):
                raise ValueError('state is not an object')
            for k, v in defaults.items():
                st.setdefault(k, v)
            backfill_offsets(st)
            _validate_state(st)
            st['_state_mtime'] = os.path.getmtime(p)
            return st
        except Exception as e:
            bad = _preserve_corrupt_state(p)
            if strict:
                print(f"REFUSED: paper state is unreadable "
                      f"({type(e).__name__}: {str(e)[:120]}); preserving "
                      f"{p} and forensic copy {bad}", flush=True)
                raise SystemExit(2)
            try:
                os.replace(p, bad)
            except Exception:
                pass
            print(f"WARN: paper state unreadable ({type(e).__name__}: "
                  f"{str(e)[:80]}) -> moved to {bad}; starting empty "
                  "(explicit non-strict load)", flush=True)
    return defaults


def mark_generation_start(st, now=None):
    """Persist the boundary of the current process generation."""
    if not isinstance(st, dict):
        raise ValueError('state is not an object')
    st['generation_started'] = int(time.time() if now is None else float(now))
    return st['generation_started']


def expire_stale_intervals(st, now=None, cycle=90, min_gap=180):
    """Close quotes left open across a process gap.

    A normal cycle closes every interval before saving.  If the process dies
    (or is stopped by the watchdog), an interval can remain with t1=None; on
    restart it would otherwise be treated as live for the entire downtime and
    could book fills from prints that arrived while the desk was down.  Always
    close those intervals at the last known cycle boundary, even for a short
    restart: the old 180s grace let a quick crash book downtime prints against
    quotes that were no longer live.  ``min_gap`` is kept for callers but no
    longer suppresses the close.
    """
    now = time.time() if now is None else float(now)
    last = st.get('last_cycle_ts')
    if last is None:
        last = st.get('_state_mtime')
    if last is None:
        return 0
    last = float(last)
    if now <= last:
        return 0
    # Do not let a quote outlive its intended next-cycle boundary, but also
    # never keep it open past the restart instant.
    cutoff = int(min(now, last + max(1.0, float(cycle))))
    n = 0
    for iv in st.get('intervals') or []:
        if iv.get('t1') is None:
            iv['t1'] = cutoff
            n += 1
    st['gap_seconds'] = int(max(0.0, now - last))
    return n


def close_open_intervals(st, now=None):
    """Close all still-open quote intervals (graceful process shutdown)."""
    now = int(time.time() if now is None else now)
    n = 0
    for iv in st.get('intervals') or []:
        if iv.get('t1') is None:
            iv['t1'] = now
            n += 1
    return n

def save_state(st):
    positions = st.get('positions') or {}
    intervals = st.get('intervals') or []
    active = [iv for iv in intervals
              if isinstance(iv, dict) and iv.get('t1') is None]
    quoted_cost = sum(float(iv.get('price') or 0.0)
                      * float(iv.get('remaining') or 0.0) for iv in active)
    quoted_positions = {
        cond: dict(pos) for cond, pos in positions.items()
        if isinstance(pos, dict)}
    for iv in active:
        cond = iv.get('cond')
        leg = iv.get('leg')
        if not isinstance(cond, str) or leg not in ('yes', 'no'):
            continue
        pos = quoted_positions.setdefault(
            cond, dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
        size = float(iv.get('remaining') or 0.0)
        price = float(iv.get('price') or 0.0)
        pos[leg] = float(pos.get(leg) or 0.0) + size
        pos[leg + '_cost'] = float(pos.get(leg + '_cost') or 0.0) + size * price
        book = ((st.get('_books_last') or {}).get(cond) or {})
        if pos.get('slug') is None and book.get('slug'):
            pos['slug'] = book['slug']
    city_costs = {}
    event_costs = {}
    for cond, pos in quoted_positions.items():
        cost = float(pos.get('yes_cost') or 0.0) + float(pos.get('no_cost') or 0.0)
        slug = pos.get('slug') or ''
        match = CITY_RE.search(slug)
        city = match.group(1) if match else '?'
        event = event_key(slug)
        city_costs[city] = city_costs.get(city, 0.0) + cost
        event_costs[event] = event_costs.get(event, 0.0) + cost
    quoted_exposure = sum(
        float(pos.get('yes_cost') or 0.0) + float(pos.get('no_cost') or 0.0)
        for pos in quoted_positions.values())
    last_ts = int(float(st.get('last_cycle_ts') or time.time()))
    cycle = int(st.get('cycle') or 0)
    audit = st.get('quote_audit')
    if not isinstance(audit, dict):
        audit = dict(version=1, first_ts=last_ts, last_ts=last_ts,
                     cycles=0, peak_quotes=0, peak_quoted_cost=0.0,
                     peak_open_exposure=0.0, peak_residual_exposure=0.0,
                     peak_city_cost=0.0, peak_event_cost=0.0)
    audit['version'] = 1
    audit['first_ts'] = min(float(audit.get('first_ts', last_ts)), last_ts)
    audit['last_ts'] = max(float(audit.get('last_ts', last_ts)), last_ts)
    audit['cycles'] = max(int(audit.get('cycles') or 0), cycle)
    active_conditions = {
        iv.get('cond') for iv in active if isinstance(iv.get('cond'), str)}
    audit['peak_quotes'] = max(
        int(audit.get('peak_quotes') or 0), len(active_conditions))
    audit['peak_quoted_cost'] = max(
        float(audit.get('peak_quoted_cost') or 0.0), quoted_cost)
    audit['peak_open_exposure'] = max(
        float(audit.get('peak_open_exposure') or 0.0),
        quoted_exposure)
    audit['peak_residual_exposure'] = max(
        float(audit.get('peak_residual_exposure') or 0.0),
        residual_cost(quoted_positions))
    audit['peak_city_cost'] = max(
        float(audit.get('peak_city_cost') or 0.0),
        max(city_costs.values(), default=0.0))
    audit['peak_event_cost'] = max(
        float(audit.get('peak_event_cost') or 0.0),
        max(event_costs.values(), default=0.0))
    audit_fields = dict(
        version=1, cycle=cycle, peak_quotes=audit['peak_quotes'],
        peak_quoted_cost=audit['peak_quoted_cost'],
        peak_open_exposure=audit['peak_open_exposure'],
        peak_residual_exposure=audit['peak_residual_exposure'],
        peak_city_cost=audit['peak_city_cost'],
        peak_event_cost=audit['peak_event_cost'])
    prior_signature = audit.get('last_event_signature')
    signature = json.dumps(audit_fields, sort_keys=True,
                           separators=(',', ':'), allow_nan=False)
    if signature != prior_signature:
        event = dict(ev='quote_audit', ts=last_ts, **audit_fields)
        event['prev_sha256'] = (audit.get('last_event_sha256')
                                or QUOTE_AUDIT_GENESIS_SHA256)
        raw_event = json.dumps(event, sort_keys=True, separators=(',', ':'),
                               allow_nan=False).encode('utf-8')
        event['record_sha256'] = hashlib.sha256(raw_event).hexdigest()
        with open(quote_audit_path(), 'a', encoding='utf-8') as event_fh:
            event_fh.write(json.dumps(
                event, sort_keys=True, separators=(',', ':'),
                allow_nan=False) + '\n')
            event_fh.flush()
            os.fsync(event_fh.fileno())
        audit['last_event_signature'] = signature
        audit['last_event_sha256'] = event['record_sha256']
        audit['last_event_ts'] = last_ts
        audit['last_event_cycle'] = cycle
    st['quote_audit'] = audit
    st['recent_keys'] = [list(k) for k in
                         _recent_print_keys(st.get('recent_keys', []), 4000)]
    st['processed_prints'] = [list(k) for k in
                              _recent_print_keys(st.get('processed_prints', []), 20000)]
    # persist _books_last too: otherwise a restart loses the last book per market
    # and the desk quotes almost nothing for ~2 min until books refresh.
    # Use a unique tmp name: a watchdog restart can briefly overlap the old
    # process, and a shared state.json.tmp lets one writer replace the other's
    # half-written file.
    pmlib.atomic_write_json(
        os.path.join(SHADOW, 'state.json'),
        {k: v for k, v in st.items()
         if not k.startswith('_') or k in ('_books_last', '_end', '_mid_hist')})

def events_path():
    return os.path.join(SHADOW, 'events.jsonl')


def quote_audit_path():
    return os.path.join(SHADOW, 'quote_audit.jsonl')


def acquire_state_lock(path=None):
    """Hold an exclusive process lock for one paper state directory."""
    global _STATE_LOCK
    import fcntl
    path = path or os.path.join(SHADOW, 'state.lock')
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    fh = open(path, 'w')
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    fh.write(str(os.getpid()))
    fh.flush()
    _STATE_LOCK = fh
    return fh


def _recent_print_keys(keys, limit=20000):
    """Keep the newest print identities by print timestamp.

    ``processed_prints`` used to be trimmed with ``list(set)[-limit:]``.  Set
    iteration is arbitrary, so a long-running desk could retain old keys and
    discard new ones; a late duplicate then had no replay guard.  Sort by the
    timestamp field (and repr for deterministic ties) before trimming.
    """
    unique = {tuple(k) for k in (keys or []) if k}
    def order(k):
        try:
            ts = float(k[0])
        except (IndexError, TypeError, ValueError):
            ts = 0.0
        return ts, repr(k)
    return sorted(unique, key=order)[-int(limit):]


def seed_processed_prints(st, limit=20000):
    """Backfill the replay guard from the recent event log on first start.

    A state written by the old 4k-key code has no processed_prints; without
    this, the first cycle after restart can replay prints still present in the
    tape.  New events carry the full sweep identity (print_ts, cond, wallet,
    side, asset); legacy events only have (print_ts, cond) and are kept as a
    conservative wildcard.
    """
    if st.get('processed_prints'):
        return 0
    path = events_path()
    if not os.path.exists(path):
        return 0
    keys = []
    for lineno, line in enumerate(open(path, encoding='utf-8'), 1):
        try:
            e = json.loads(line, parse_constant=_state_json_constant)
        except Exception as exc:
            raise ValueError(
                f'{path}: malformed event line {lineno}: {exc}') from exc
        if not isinstance(e, dict):
            raise ValueError(f'{path}: event line {lineno} is not an object')
        if e.get('ev') == 'fill' and e.get('print_ts') is not None and e.get('cond'):
            if all(k in e for k in ('wallet', 'side', 'asset')):
                keys.append((e['print_ts'], e['cond'],
                             str(e.get('wallet') or '').lower(),
                             str(e.get('side') or ''),
                             str(e.get('asset') or '')))
            else:
                keys.append((e['print_ts'], e['cond']))
    st['processed_prints'] = [list(k) for k in _recent_print_keys(keys, limit)]
    legacy = [k for k in st['processed_prints'] if len(k) == 2]
    if legacy:
        st['legacy_processed_until'] = max(float(k[0]) for k in legacy)
    return len(st['processed_prints'])

def reconcile_events_file(st):
    """WAL reconcile: the event log must never contain lines beyond what the
    state has committed (`ev_size`).

    Ordering inside a cycle is: append events -> flush -> record the new file
    size in state -> atomically save state.  A crash between the flush and the
    state save leaves duplicated events on disk whose ledger effect was lost;
    the restart would re-read the same tape and re-emit them.  Truncating to
    the committed size at startup makes the (events, state) pair exactly-once:
    uncommitted tails are discarded and then regenerated by the replay.

    Legacy states have no `ev_size`; adopt the current complete-line prefix.
    A committed size that is missing (file shorter than state), ends inside a
    line, or contradicts the WAL protocol is a ledger emergency: refuse to
    start rather than silently re-anchor and produce a plausible-looking but
    incomplete replay.
    """
    path = events_path()
    size = os.path.getsize(path) if os.path.exists(path) else 0
    committed = st.get('ev_size')
    if (not isinstance(committed, int) or isinstance(committed, bool)
            or committed < 0):
        adopted = size
        if size:
            with open(path, 'rb') as fh:
                raw = fh.read()
            if not raw.endswith(b'\n'):
                adopted = raw.rfind(b'\n') + 1
                with open(path, 'r+b') as fh:
                    fh.truncate(adopted)
        st['ev_size'] = adopted
        return ('migrated', adopted)
    if size < committed:
        print(f"REFUSED: {path} is {size} bytes but state ev_size is "
              f"{committed}; committed events are missing. Preserve both "
              f"files and recover the ledger before restarting.", flush=True)
        raise SystemExit(2)
    if size and committed:
        with open(path, 'rb') as fh:
            fh.seek(committed - 1)
            if fh.read(1) != b'\n':
                print(f"REFUSED: state ev_size {committed} is not a complete-"
                      f"line boundary in {path}. Preserve both files for "
                      f"recovery.", flush=True)
                raise SystemExit(2)
    if size > committed:
        # drop the uncommitted tail (a crash after flush, before state save)
        with open(path, 'r+') as fh:
            fh.truncate(committed)
        return ('truncated', size - committed)
    return ('ok', 0)

def tail_jsonl(path, off):
    """Read new complete lines from an append-only file. Returns (rows, new_off).

    A malformed complete line is data loss waiting to happen, so it raises
    instead of being skipped.  A torn final line (no newline yet) is left for
    the next read.  Rows must be JSON objects; the tape and event files never
    legitimately contain scalar or array rows.
    """
    if not os.path.exists(path): return [], off
    if (not isinstance(off, int) or isinstance(off, bool) or off < 0):
        raise ValueError(f'{path}: invalid JSONL offset {off!r}')
    size = os.path.getsize(path)
    if off > size:
        # The file was truncated, deduped, or rotated.  Replaying it from zero
        # can book fills against ancient prints, so fail closed: resume at the
        # new end and let the next append be the first row we process.
        print(f'WARNING: {path} shrank below offset {off} ({size} bytes); '
              f'resuming at the new end without replaying history', flush=True)
        return [], size
    with open(path, 'rb') as fh:
        fh.seek(off)
        data = fh.read()
    rows, nl = [], data.rfind(b'\n')
    if nl < 0: return [], off
    new_off = off + nl + 1
    row_off = off
    for raw in data[:nl].split(b'\n'):
        if not raw.strip():
            row_off += len(raw) + 1
            continue
        try:
            row = json.loads(raw.decode('utf-8'),
                             parse_constant=_state_json_constant)
        except Exception as exc:
            raise ValueError(
                f'{path}: malformed complete JSONL row at byte {row_off}: '
                f'{exc}') from exc
        if not isinstance(row, dict):
            raise ValueError(
                f'{path}: JSONL row at byte {row_off} is not an object')
        rows.append(row)
        row_off += len(raw) + 1
    return rows, new_off


def tail_book_rows(st, books_file=None, empty_file=None):
    """Read normal books plus the tombstone sidecar with independent offsets."""
    books_file = BOOKS_FILE if books_file is None else books_file
    empty_file = EMPTY_BOOKS_FILE if empty_file is None else empty_file
    offsets = st.setdefault('offsets', {})
    rows = []
    for path in (books_file, empty_file):
        if not path:
            continue
        key = os.path.basename(path)
        new, offsets[key] = tail_jsonl(path, offsets.get(key, 0))
        rows.extend(new)
    return rows

def latest_books(new_rows, state, keep):
    """new_rows: freshly tailed book rows. state['_books_last'] holds latest per cond.

    Validate the complete row before it can influence quotes or be persisted
    into state._books_last.  A malformed/crossed book is tape corruption and
    must stop the desk instead of producing an off-grid or impossible quote.
    """
    last = state.setdefault('_books_last', {})
    ts_now = time.time()
    for cond in list(last):
        try:
            existing_ts = float(last[cond].get('ts'))
        except (AttributeError, TypeError, ValueError, OverflowError):
            last.pop(cond, None)
            continue
        if (not math.isfinite(existing_ts) or existing_ts <= 0
                or existing_ts > ts_now + 300):
            last.pop(cond, None)
    for b in new_rows:
        if b.get('empty') is True:
            try:
                c = str(b['cond'])
                ts = float(b['ts'])
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f'malformed empty-book row: {b!r}') from exc
            if (not c or not math.isfinite(ts) or ts <= 0
                    or ts > ts_now + 300):
                raise ValueError(f'invalid empty-book row: {b!r}')
            if c not in last or ts >= float(last[c].get('ts', 0.0)):
                last[c] = dict(cond=c, ts=ts, empty=True)
            continue
        try:
            c = str(b['cond'])
            ts = float(b['ts'])
            prices = [float(b[k]) for k in
                      ('yes_bid', 'yes_ask', 'no_bid', 'no_ask')]
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'malformed book row: {b!r}') from exc
        valid_tick = True
        if b.get('tick') is not None:
            try:
                tick = float(b['tick'])
                valid_tick = math.isfinite(tick) and tick > 0
            except (TypeError, ValueError, OverflowError):
                valid_tick = False
        sizes = []
        for key in ('yes_bid_sz', 'no_bid_sz', 'yes_ask_sz', 'no_ask_sz'):
            if b.get(key) is None:
                continue
            try:
                sizes.append(float(b[key]))
            except (TypeError, ValueError, OverflowError):
                sizes.append(-1.0)
        if (not c or not math.isfinite(ts) or ts <= 0
                or ts > ts_now + 300
                or any(not math.isfinite(p) or not (0.0 <= p <= 1.0)
                       for p in prices)
                or prices[0] > prices[1] or prices[2] > prices[3]
                or not valid_tick
                or any(not math.isfinite(s) or s < 0 for s in sizes)):
            raise ValueError(f'invalid book row: {b!r}')
        b = dict(b, cond=c, ts=ts)
        b['yes_bid'], b['yes_ask'], b['no_bid'], b['no_ask'] = prices
        if c not in last or b['ts'] >= last[c]['ts']:
            last[c] = b
    return {c: b for c, b in last.items()
            if not b.get('empty')
            and ts_now - b['ts'] <= keep and b['ts'] <= ts_now + 300}

_UNI_LAST = {'uni': None}

def load_universe(path=None):
    path = path or UNI_FILE
    # universe.json is rewritten by recorder/sweeper every 30 min.  Writers use
    # atomic_write_json (tmp+rename), but a *killed* legacy writer can still
    # leave a partial file, so retry briefly and then fall back to the last good
    # copy instead of crashing the desk into a watchdog restart loop (the
    # 2026-10-14 13:34 crash-restart produced duplicated fill events that way).
    uni = None
    for attempt in range(3):
        try:
            uni = json.load(open(path))
            if not isinstance(uni, list):
                raise ValueError('universe is not a list')
            break
        except Exception as e:
            uni = None
            if attempt == 0:
                print(f"universe.json unreadable ({e}); retrying", flush=True)
            time.sleep(1.0)
    if uni is None:
        if _UNI_LAST['uni'] is None:
            # cold start with a corrupt file: skip this cycle rather than die
            print("universe.json unreadable and no cached copy; skipping cycle", flush=True)
            return [], {}, {}, {}
        uni = _UNI_LAST['uni']
    _UNI_LAST['uni'] = uni
    tok, vol, tick = {}, {}, {}
    clean = []
    for r in uni:
        if not isinstance(r, dict):
            continue
        cond, yes, no = r.get('conditionId'), r.get('yes'), r.get('no')
        if not cond or yes is None or no is None:
            continue
        cond, yes, no = str(cond), str(yes), str(no)
        if not cond or not yes or not no:
            continue
        try:
            vol24 = float(r.get('vol24', 0) or 0)
        except (TypeError, ValueError, OverflowError):
            vol24 = 0.0
        if not math.isfinite(vol24) or vol24 < 0:
            vol24 = 0.0
        try:
            row_tick = float(r.get('tick') or 0.001)
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(row_tick) or row_tick <= 0:
            continue
        row = dict(r, vol24=vol24, tick=row_tick)
        clean.append(row)
        tok[cond] = (yes, no)
        vol[cond] = vol24
        # the market's real tick (0.001 or 0.01).  Books do NOT carry it, so it
        # must come from the universe or live orders land off-grid and are rejected.
        tick[cond] = row_tick
        if 'end' in r:
            tok.setdefault('_end', {}).setdefault(cond, r['end'])
    _UNI_LAST['uni'] = clean
    return clean, tok, vol, tick

_PYES_STALE_WARN = {'at': 0.0}


def load_pyes(max_age=2700):
    """Read the latest complete weather snapshot without blocking the desk.

    Weather refresh runs in scripts/weather_daemon.py.  A stale snapshot is
    preferable to a synchronous 2-minute forecast/METAR fetch inside every
    quote cycle.  p_yes still feeds the dead-leg gate, quote instrumentation
    (q_pyes) and eq_wx; the official carry arms' main price/spread/stable
    selection does not require minute-fresh weather data.
    """
    fs = sorted(glob.glob(os.path.join(WDIR_, 'probs_*.json')))
    if not fs:
        return {}, {}
    for path in reversed(fs):
        try:
            d = pmlib.load_json_strict(path)
        except Exception:
            continue
        if pmlib.is_error_payload(d):
            continue
        if not isinstance(d, dict) or not isinstance(d.get('rows'), list):
            continue
        age = time.time() - os.path.getmtime(path)
        if age > max_age and time.time() - _PYES_STALE_WARN['at'] > 600:
            print(f'p_yes snapshot stale ({age / 60:.0f}min); '
                  f'using {os.path.basename(path)} until weather_daemon refreshes',
                  flush=True)
            _PYES_STALE_WARN['at'] = time.time()
        out = {}
        for row in d['rows']:
            if not isinstance(row, dict):
                continue
            cond, p = row.get('cond'), row.get('p_yes')
            try:
                p = float(p)
            except (TypeError, ValueError, OverflowError):
                continue
            if cond and 0.0 <= p <= 1.0:
                out[str(cond)] = p
        return out, d
    return {}, {}

# ---------------------------------------------------------------- fills
def process_prints(prints, st, events_fh, now):
    """Replay new prints against active order intervals. Returns fills list.

    Prints arrive in LATE batches (the sweeper polls each market on a schedule),
    so one print may be matched against an interval quoted in an EARLIER cycle,
    when the book was elsewhere.  We therefore carry a RUNNING inventory through
    the replay and enforce the same "never complete a pair above $1" rule the
    quote engine applies at quote time: if we already hold one leg, a fill on the
    opposite leg is accepted only while the two legs still cost <= $1 - min_edge.
    This mirrors a live desk that cancels / re-prices the opposite quote the
    instant one leg fills, and stops phantom loss-pairs (a stale Yes bid and a
    stale No bid, quoted in different cycles, both filling to sum > $1).  The
    global max_exposure cap is enforced at fill time too: late prints can fill
    intervals quoted before other fills consumed the remaining budget.
    """
    # A newly listed market can trade before its token reaches the local
    # asset index.  Do not discard that print permanently: keep it in a small
    # pending queue and retry it after the index refresh.  The caller's
    # ``recent_keys`` dedup happens before this function, so a skipped print
    # would otherwise never be seen again after the tape offset advances.
    pending = st.get('pending_prints') or []
    if not isinstance(pending, list):
        raise ValueError('state.pending_prints is not a list')
    prints = collapse_prints(prints)
    prints = [p for p in prints if p['ts'] >= now - 7200]
    combined, seen_sweeps = [], set()
    for p in list(pending) + prints:
        if not isinstance(p, dict):
            raise ValueError(f'malformed pending print: {p!r}')
        if not all(k in p for k in ('ts', 'asset', 'side', 'levels', 'total')):
            raise ValueError(f'pending print missing fields: {p!r}')
        try:
            ts = float(p['ts'])
            levels = p['levels']
            total = float(p['total'])
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'invalid pending print: {p!r}') from exc
        if (not math.isfinite(ts) or ts < now - 7200 or not levels
                or not math.isfinite(total) or total <= 0):
            continue
        key = print_sweep_key(p)
        if key in seen_sweeps:
            continue
        seen_sweeps.add(key)
        combined.append(p)
    prints = combined
    active = [iv for iv in st['intervals'] if iv['t1'] is None or iv['t1'] > min(p['ts'] for p in prints)] \
             if prints else []
    by_cond_leg = {}
    for iv in active:
        by_cond_leg.setdefault((iv['cond'], iv['leg']), []).append(iv)
    min_edge = CFG.get('min_edge', 0.01)
    max_exposure = float(CFG.get('max_exposure', 1e9))
    max_event = (float(CFG['max_event_exposure'])
                 if CFG.get('max_event_exposure') is not None else None)
    max_city = (float(CFG['max_city_exposure'])
                if CFG.get('max_city_exposure') is not None else None)
    max_residual = (float(CFG['max_residual_exposure'])
                    if CFG.get('max_residual_exposure') is not None else None)
    total_cost = sum(p['yes_cost'] + p['no_cost'] for p in st['positions'].values())
    def cond_event(cond):
        slug = ((st.get('_books_last') or {}).get(cond) or {}).get('slug')
        if not slug:
            slug = (st.get('positions', {}).get(cond) or {}).get('slug')
        return event_key(slug) if slug else cond
    event_cost = {}
    if max_event is not None:
        for c, p in st.get('positions', {}).items():
            ev = cond_event(c)
            event_cost[ev] = event_cost.get(ev, 0.0) + p['yes_cost'] + p['no_cost']
    city_cost = {}
    if max_city is not None:
        for c, p in st.get('positions', {}).items():
            city = condition_city(c, positions=st.get('positions'),
                                  books_last=st.get('_books_last'))
            city_cost[city] = city_cost.get(city, 0.0) + \
                p['yes_cost'] + p['no_cost']
    residual_state = {
        c: dict(yes=float(p.get('yes') or 0.0),
                no=float(p.get('no') or 0.0),
                yes_cost=float(p.get('yes_cost') or 0.0),
                no_cost=float(p.get('no_cost') or 0.0))
        for c, p in st.get('positions', {}).items() if isinstance(p, dict)}
    if max_residual is not None:
        st['residual_peak'] = max(
            float(st.get('residual_peak') or 0.0),
            residual_cost(residual_state))
    run = {}
    def inv_of(cond):
        if cond not in run:
            p = st['positions'].get(cond)
            run[cond] = (dict(yes=p['yes'], no=p['no'], yes_cost=p['yes_cost'], no_cost=p['no_cost'])
                         if p else dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
        return run[cond]
    def cap_ok(r, acq_leg, price):
        """True iff filling `acq_leg` at `price` keeps the pair <= $1 - min_edge."""
        opp = 'no' if acq_leg == 'yes' else 'yes'
        if r[opp] > 1e-9:
            opp_avg = r[opp + '_cost'] / r[opp]
            if opp_avg + price > 1 - min_edge:
                return False
        return True
    fills = []
    unresolved = []
    done = set(tuple(k) for k in st.get('processed_prints', []))
    # Legacy keys were (print_ts, cond) before wallet/asset identity was added.
    # They cannot distinguish two independent wallets trading the same asset in
    # the same second.  Keep them only for prints at or before the newest
    # legacy timestamp; applying them as an unbounded wildcard silently drops a
    # distinct wallet's fill after the state migration window.
    legacy_done = {k for k in done if len(k) == 2}
    legacy_cutoff = st.get('legacy_processed_until')
    if (not isinstance(legacy_cutoff, (int, float))
            or isinstance(legacy_cutoff, bool)):
        legacy_cutoff = max((float(k[0]) for k in legacy_done), default=0.0)
    else:
        legacy_cutoff = float(legacy_cutoff)

    def sleeve_alloc(iv, take):
        """Split one fill across the sleeves that shared its quote level.

        Combined arms merge equal-price rows to avoid double-counting a print.
        The proportion is based on the still-resting size of each sleeve, so a
        partially filled merged quote keeps the same ownership split.
        """
        rem = iv.get('sleeve_remaining')
        if not rem:
            return None
        rem = {k: max(0.0, float(v)) for k, v in rem.items() if float(v) > 1e-12}
        total = sum(rem.values())
        if total <= 1e-12:
            return None
        left = float(take)
        alloc = {}
        keys = list(rem)
        for i, key in enumerate(keys):
            qty = left if i == len(keys) - 1 else float(take) * rem[key] / total
            qty = min(qty, rem[key])
            if qty > 1e-12:
                alloc[key] = qty
                iv['sleeve_remaining'][key] = max(0.0, rem[key] - qty)
            left -= qty
        return alloc

    for p in prints:
        side, asset, ts = p['side'], p['asset'], p['ts']
        levels = p['levels']
        pmin = min(px for px, _sz in levels)
        pmax = max(px for px, _sz in levels)
        cond_leg = st['_amap'].get(asset)
        if not cond_leg:
            # Retry after a later asset-index refresh.  It is not a processed
            # print: adding it to ``done`` would make the miss permanent.
            unresolved.append(p)
            continue
        cond, leg = cond_leg
        pkey = (ts, cond, str(p.get('wallet') or '').lower(),
                str(side or ''), str(asset or ''))
        if (pkey in done
                or (ts <= legacy_cutoff and (ts, cond) in legacy_done)):
            continue
        other = 'no' if leg == 'yes' else 'yes'
        r = inv_of(cond)
        if side == 'SELL':
            candidates = by_cond_leg.get((cond, leg), [])
            # Quote intervals are half-open [t0, t1).  A replacement closes
            # the old interval at the same second that the new one opens; an
            # inclusive end made one print fill both copies (2026-10-24 HK
            # 33C: 25 shares booked twice at t1=t0=1792802030).
            time_cands = [iv for iv in candidates
                          if iv['t0'] <= ts and (iv['t1'] is None or ts < iv['t1'])]
            cands = [iv for iv in time_cands if pmin <= iv['price'] + 1e-9]
        else:
            candidates = by_cond_leg.get((cond, other), [])
            time_cands = [iv for iv in candidates
                          if iv['t0'] <= ts and (iv['t1'] is None or ts < iv['t1'])]
            cands = [iv for iv in time_cands if iv['price'] >= (1 - pmax) - 1e-9]
        # A late print can arrive before the matching interval is visible in
        # this process's state snapshot.  Do not mark it processed when no
        # time-eligible interval exists for a condition the desk is quoting;
        # retry it on a later cycle instead.
        if not time_cands:
            if any(iv.get('cond') == cond for iv in st['intervals']):
                unresolved.append(p)
            else:
                done.add(pkey)
            continue
        done.add(pkey)
        cands = [iv for iv in cands if cap_ok(r, iv['leg'], iv['price'])]
        if not cands: continue
        # A taker sweep hits the most attractive resting bid first: highest
        # price for a SELL, and highest NO bid (lowest synthetic YES ask) for a
        # mint.  Sorting ascending on SELL filled a worse rung first.
        cands.sort(key=lambda iv: (-iv['price'], iv['t0']))
        used = 0.0
        for iv in cands:
            left = sweep_reach(p, iv['price'], side) - used
            if left <= 1e-9: continue
            # FIFO queue at the touch: the incoming print must first consume
            # the depth recorded when we joined the level.  This is opt-in so
            # all existing arms keep their original no-queue (upper-bound)
            # behaviour; the queue arm uses --queue --sticky.
            if CFG.get('queue'):
                ahead = float(iv.get('ahead') or 0.0)
                if ahead > 1e-9:
                    eaten = min(left, ahead)
                    iv['ahead'] = ahead - eaten
                    left -= eaten
                    used += eaten
                    if left <= 1e-9:
                        break
            take = min(left, iv['remaining'])
            if iv['price'] > 1e-12:
                take = min(take, max(0.0, max_exposure - total_cost) / iv['price'])
            ev = cond_event(cond)
            if max_event is not None:
                room = max_event - event_cost.get(ev, 0.0)
                if room <= 1e-9:
                    continue
                if iv['price'] > 1e-12:
                    take = min(take, room / iv['price'])
            city = (condition_city(cond, positions=st.get('positions'),
                                   books_last=st.get('_books_last'))
                    if max_city is not None else None)
            if max_city is not None:
                room = max_city - city_cost.get(city, 0.0)
                if room <= 1e-9:
                    continue
                if iv['price'] > 1e-12:
                    take = min(take, room / iv['price'])
            if max_residual is not None:
                fit, _before = _residual_fit(
                    residual_state, cond, iv['leg'], iv['price'], take,
                    max_residual)
                take = min(take, fit)
            if take <= 1e-9: continue
            iv['remaining'] -= take; left -= take
            used += take
            r[iv['leg']] += take
            r[iv['leg'] + '_cost'] += take * iv['price']
            total_cost += take * iv['price']
            if max_event is not None:
                event_cost[ev] = event_cost.get(ev, 0.0) + take * iv['price']
            if max_city is not None:
                city_cost[city] = city_cost.get(city, 0.0) + take * iv['price']
            if max_residual is not None:
                residual_state[cond] = _add_leg(
                    residual_state.get(cond) or dict(
                        yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0),
                    iv['leg'], iv['price'], take)
                st['residual_peak'] = max(
                    float(st.get('residual_peak') or 0.0),
                    residual_cost(residual_state))
            alloc = sleeve_alloc(iv, take)
            fill = dict(ts=ts, cond=cond, leg=iv['leg'], price=iv['price'], size=take,
                        cause='sell' if side == 'SELL' else 'mint',
                        wallet=p.get('wallet'), asset=asset, print_ts=ts)
            if iv.get('sleeves'):
                fill['sleeves'] = list(iv['sleeves'])
            if alloc is not None:
                fill['sleeve_alloc'] = alloc
            fills.append(fill)
            event = dict(ev='fill', ts=int(time.time()), print_ts=ts,
                cond=cond, leg=iv['leg'], price=iv['price'], size=take,
                cause='sell' if side == 'SELL' else 'mint',
                wallet=p.get('wallet'), side=side, asset=asset,
                q_bid=iv.get('q_bid'), q_bid_sz=iv.get('q_bid_sz'), q_pyes=iv.get('q_pyes'),
                t0=iv.get('t0'), **event_market_meta(st, cond))
            if iv.get('sleeves'):
                event['sleeves'] = list(iv['sleeves'])
            if alloc is not None:
                event['sleeve_alloc'] = alloc
            events_fh.write(json.dumps(event) + '\n')
    st['processed_prints'] = [list(k) for k in _recent_print_keys(done)]
    # Bound the retry queue; a print older than the two-hour fill window is
    # already ineligible and must not make state.json grow without limit.
    st['pending_prints'] = unresolved[-2000:]
    for f in fills:
        pos = st['positions'].setdefault(f['cond'], dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
        # freeze the market's end date now: the universe refresh drops closed
        # markets, and settle() must not lose track of when to redeem them.
        if 'end' not in pos:
            e = (st.get('_end') or {}).get(f['cond'])
            if e: pos['end'] = e
        # Keep the city-date event key with the position.  Without this, a
        # settled condition loses its slug when the universe rotates and the
        # long-horizon report collapses every old event into '?'.
        if 'slug' not in pos:
            b = (st.get('_books_last') or {}).get(f['cond']) or {}
            if b.get('slug'):
                pos['slug'] = b['slug']
        if pos[f['leg']] <= 1e-9:
            pos[f['leg'] + '_ts'] = f.get('ts') or f.get('print_ts') or time.time()
        pos[f['leg']] += f['size']
        pos[f['leg'] + '_cost'] += f['size'] * f['price']
        st['cash'] -= f['size'] * f['price']
        st['fills_count'] += 1
    return fills

def do_merges(st, events_fh, min_pair=0.0):
    """Merge complete pairs for $1 each."""
    n = 0.0
    for cond, pos in st['positions'].items():
        m = min(pos['yes'], pos['no'])
        if m <= max(min_pair, 1e-9): continue
        yes_avg = pos['yes_cost'] / pos['yes'] if pos['yes'] else 0
        no_avg  = pos['no_cost'] / pos['no'] if pos['no'] else 0
        gain = m * (1.0 - yes_avg - no_avg)
        st['cash'] += m
        st['realized'] += gain
        st['merged_sets'] += m
        pos['yes'] -= m; pos['no'] -= m
        pos['yes_cost'] -= yes_avg * m; pos['no_cost'] -= no_avg * m
        if pos['yes'] <= 1e-9:
            pos.pop('yes_ts', None)
        if pos['no'] <= 1e-9:
            pos.pop('no_ts', None)
        n += m
        events_fh.write(json.dumps(dict(
            ev='merge', ts=int(time.time()), cond=cond, size=m,
            yes_avg=yes_avg, no_avg=no_avg, gain=gain,
            **event_market_meta(st, cond, pos))) + '\n')
    return n


def complete_naked(st, events_fh, books, cfg, now=None):
    """Complete a one-sided position into a risk-free pair by TAKING the opposite
    leg at its ask, when held_avg + opp_ask <= 1 - min_edge.

    This is strictly better than flattening: instead of realising a spread loss
    on the naked leg, we lock a merge profit (buy missing leg cheap, merge $1).
    Runs BEFORE flatten_naked so only truly un-completable legs get flattened.
    """
    if not cfg.get('complete_naked'):
        return 0.0
    min_edge = float(cfg.get('complete_min_edge') or cfg.get('min_edge', 0.01))
    done = 0.0
    for cond, pos in st['positions'].items():
        y, n = pos.get('yes', 0.0), pos.get('no', 0.0)
        if abs(y - n) <= 1e-9:
            continue
        leg = 'yes' if y > n else 'no'          # the side we already hold
        opp = 'no' if leg == 'yes' else 'yes'
        qty = abs(y - n)
        b = books.get(cond)
        if not b:
            continue
        opp_ask = b.get('no_ask') if opp == 'no' else b.get('yes_ask')
        try:
            opp_ask = float(opp_ask)
        except Exception:
            continue
        if opp_ask <= 0 or opp_ask >= 1:
            continue
        ask_sz_raw = b.get(opp + '_ask_sz')
        if ask_sz_raw is not None:
            try:
                ask_sz = float(ask_sz_raw)
            except (TypeError, ValueError):
                continue
            if not (ask_sz > 0):
                continue
            qty = min(qty, ask_sz)
        held_avg = (pos.get(leg + '_cost', 0.0) / pos.get(leg)) if pos.get(leg) else 0.0
        if held_avg + opp_ask > 1 - min_edge:
            continue
        cost = qty * opp_ask
        st['cash'] -= cost
        if pos.get(opp, 0.0) <= 1e-9:
            pos[opp + '_ts'] = int(time.time())
        pos[opp] = pos.get(opp, 0.0) + qty
        pos[opp + '_cost'] = pos.get(opp + '_cost', 0.0) + cost
        done += qty
        event_ts = int(time.time())
        events_fh.write(json.dumps(dict(ev='complete', ts=event_ts, print_ts=event_ts, cond=cond,
            leg=opp, price=opp_ask, size=qty, held_avg=held_avg,
            lock=1 - held_avg - opp_ask,
            **event_market_meta(st, cond, pos, book=b))) + '\n')
    return done


def flatten_naked(st, events_fh, books, cfg, now=None):
    """Sell residual naked shares at the current bid instead of holding them to
    settlement, AFTER a grace period so pairs can still complete across cycles.

    The reference desk's failure mode is exactly this: its paired merges earn a
    thin edge, but the unpaired legs it carries to expiry bleed it all back
    (naked YES -$39K, naked NO -$83K, open tail -$14K).  This step converts that
    uncertain settlement loss into a small, known spread cost: once a bucket has
    been one-sided for longer than `flatten_grace` seconds, the excess is sold at
    the touch bid and booked as realized P&L.  Off by default.

    Caveats (documented): fills at the recorded best bid assume external depth
    there; if our own quote is the touch this is optimistic.
    """
    if not cfg.get('flatten_naked'):
        return 0.0
    now = time.time() if now is None else now
    min_qty = float(cfg.get('flatten_min') or 0.0)
    grace = float(cfg.get('flatten_grace') or 0.0)
    max_loss_frac = cfg.get('flatten_max_loss_frac')
    sold = 0.0
    for cond, pos in st['positions'].items():
        y, n = pos.get('yes', 0.0), pos.get('no', 0.0)
        if abs(y - n) <= 1e-9:
            pos.pop('naked_since', None)
            continue
        # remember when this bucket first became one-sided
        if 'naked_since' not in pos:
            pos['naked_since'] = now
        if now - pos['naked_since'] < grace:
            continue
        leg = 'yes' if y > n else 'no'
        qty = abs(y - n)
        if qty < max(min_qty, 1e-9):
            continue
        b = books.get(cond)
        if not b:
            continue
        bid = b.get('yes_bid') if leg == 'yes' else b.get('no_bid')
        try:
            bid = float(bid)
        except Exception:
            continue
        if bid <= 0:
            continue
        avg = (pos.get(leg + '_cost', 0.0) / pos.get(leg)) if pos.get(leg) else 0.0
        # Only flatten CHEAP legs (likely losers held to zero); hold expensive
        # favourites that will likely redeem at $1 (flattening them forfeits the
        # payout for a tiny spread saving -- observed live on NO 0.88/0.94).
        max_entry = cfg.get('flatten_max_entry')
        if max_entry is not None and avg > float(max_entry):
            continue
        if max_loss_frac is not None and avg > 0 and (avg - bid) / avg > max_loss_frac:
            continue
        proceeds = qty * bid
        cost = avg * qty
        pnl = proceeds - cost
        st['cash'] += proceeds
        st['realized'] += pnl
        pos[leg] -= qty
        pos[leg + '_cost'] -= cost
        pos.pop('naked_since', None)
        sold += qty
        events_fh.write(json.dumps(dict(ev='flatten', ts=int(time.time()), cond=cond,
            leg=leg, price=bid, size=qty, avg=avg, pnl=pnl,
            **event_market_meta(st, cond, pos, book=b))) + '\n')
    return sold


HIST_END_FILES = ('data/tape/universe.json', 'data/tape/universe_hist.jsonl')


def historical_ends(conds, paths=None):
    """conditionId -> endDate for the requested conditions, from tape history.

    recorder.universe() drops a market once its endDate passes, so a position
    created from a late print can lack `end` forever.  universe.json is checked
    first (small); universe_hist.jsonl is a 367MB append-only file, streamed
    only for the few missing condition ids and stopping as soon as all are
    found.  Never read the full history into memory.
    """
    want = set(conds or ())
    ends = {}
    if not want:
        return ends
    for path in (paths or HIST_END_FILES):
        if not os.path.exists(path):
            continue
        with open(path) as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                rows = d.get('rows') if isinstance(d, dict) else d
                for r in rows or []:
                    if not isinstance(r, dict):
                        continue
                    c = r.get('conditionId')
                    if c in want and r.get('end'):
                        ends[c] = r['end']
        if want <= set(ends):
            break
    return ends


def merge_ends(old, new):
    """Sticky merge: an endDate once learned is never dropped."""
    return {**(old or {}), **(new or {})}


def freeze_ends(st, end_map):
    """Permanently record each open position's market end date.

    recorder.universe() drops a market the moment its endDate passes, so a
    position that never got 'end' at fill time (older state, or a fill in the
    same cycle a new market appeared) could otherwise NEVER be redeemed by
    settle().  Idempotent: only fills in positions still missing 'end'.
    """
    n = 0
    for cond, pos in st['positions'].items():
        if 'end' not in pos:
            e = (end_map or {}).get(cond)
            if e:
                pos['end'] = e
                n += 1
    return n


def settle(st, events_fh, universe_end, fetch=True):
    """Redeem positions in markets whose endDate has passed.

    Resolution source: CLOB /markets/<conditionId> -> tokens[].winner
    (gamma's condition filter is unreliable: `condition_id` is ignored).

    `fetch=False` drains the permanent cache only (zero network cost) -- the
    desk calls it every cycle so a settled cohort converges in minutes; the
    network pass stays on its slower 40-cycle rotation.
    """
    from pmlib import fetch as pmfetch, remember_resolution, utc_epoch
    now = time.time()
    due = []
    for cond, pos in list(st['positions'].items()):
        if pos['yes'] <= 0 and pos['no'] <= 0: continue
        end_iso = pos.get('end') or universe_end.get(cond)
        if not end_iso: continue
        end_ts = utc_epoch(end_iso)
        if end_ts is None: continue
        if now > end_ts + 3600: due.append(cond)
    try:
        cache = pmlib.resolved_cache(with_provenance=True)
    except TypeError:
        # Compatibility with callers/tests that stub the legacy zero-argument
        # cache seam.  Such rows are legacy evidence and the formal gate will
        # reject their settle events rather than treating them as raw proof.
        cache = pmlib.resolved_cache()
    got = 0
    # Pass 1: cache hits.  A resolution never changes, so these need no
    # network and must NOT be capped by the fetch budget -- a mature cohort
    # (150+ resolved conditions) otherwise needs hours of 60-minute rotations
    # to reach 100% coverage (2026-10-19: desk at 52/159 while the shared
    # cache already held 151/186).
    uncached = []
    for cond in due:
        win = cache.get(cond)
        if win is not None:
            got += _book_settle(st, events_fh, cond, win)
        else:
            uncached.append(cond)
    if not fetch:
        return got
    if len(uncached) > 40:
        # A fixed due[:40] window re-tries the SAME head every cycle: positions
        # behind a cluster of markets that have not been marked closed yet would
        # starve (observed on settlement night: 137 due, cluster at the head).
        # Rotate instead -- every due position is attempted within a few cycles.
        random.shuffle(uncached)
    t_settle = time.monotonic()
    for cond in uncached[:40]:
        if time.monotonic() - t_settle > SETTLE_BUDGET:
            break
        try:
            d = pmfetch(f"https://clob.polymarket.com/markets/{cond}", force=True,
                        timeout=SETTLE_FETCH_TIMEOUT, tries=1)
        except Exception:
            continue
        if not isinstance(d, dict) or not d.get('closed'): continue
        win = {}
        for t in (d.get('tokens') or []):
            if 'winner' in t: win[str(t.get('outcome', '')).lower()] = bool(t['winner'])
        if 'yes' not in win or 'no' not in win: continue
        if win['yes'] == win['no']:
            # closed but not resolved yet (or a split payout): 'winner' is
            # false on BOTH tokens.  Settling here would zero the position
            # for $0 -- wait until the CLOB names exactly one winner.
            continue
        try:
            remember_resolution(cond, win, raw_market=d)
        except TypeError:
            # Backward-compatible test/caller seam; the resulting cache row is
            # legacy and formal gate evaluation rejects it as raw proof.
            remember_resolution(cond, win)
        cache[cond] = win
        got += _book_settle(st, events_fh, cond, win)
    return got


def _resolution_sha256(cond, resolution_yes, resolution_no, source, end=None,
                       raw_market_sha256=None):
    payload = dict(
        cond=cond, yes=bool(resolution_yes), no=bool(resolution_no),
        source=source, closed=True, endDate=end,
        tokens=[dict(outcome='yes', winner=bool(resolution_yes)),
                dict(outcome='no', winner=bool(resolution_no))])
    if raw_market_sha256 is not None:
        payload['raw_market_sha256'] = raw_market_sha256
    return hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(',', ':'),
        allow_nan=False).encode('utf-8')).hexdigest()


def _raw_market_end(raw):
    for key in ('endDate', 'end_date', 'endDateIso', 'end_date_iso'):
        value = raw.get(key)
        if value is not None:
            return value
    return None


def _raw_market_winners(raw):
    tokens = raw.get('tokens') if isinstance(raw, dict) else None
    if not isinstance(tokens, list):
        raise ValueError('settlement raw market tokens are missing')
    winners = {}
    for token in tokens:
        if not isinstance(token, dict):
            raise ValueError('settlement raw market token is invalid')
        outcome = str(token.get('outcome') or '').lower()
        if outcome not in ('yes', 'no') or outcome in winners:
            raise ValueError('settlement raw market token outcomes are invalid')
        if not isinstance(token.get('winner'), bool):
            raise ValueError('settlement raw market token winner is invalid')
        winners[outcome] = token['winner']
    if set(winners) != {'yes', 'no'} or winners['yes'] == winners['no']:
        raise ValueError('settlement raw market has no definite winner')
    return winners


def _book_settle(st, events_fh, cond, win, raw_market=None):
    """Book one resolved condition: cash, realized, event, zeroed position.

    Shared by the cache-hit and fetched paths so both leave identical state
    (including the permanent `settled` marker post_settle's threshold needs).
    """
    pos = st['positions'][cond]
    if pos['yes'] <= 0 and pos['no'] <= 0:
        return 0
    if raw_market is None and isinstance(win, dict):
        raw_market = win.get('raw_market')
    raw_sha256 = None
    if raw_market is not None:
        if not isinstance(raw_market, dict):
            raise ValueError('settlement raw market response is invalid')
        raw_sha256 = pmlib.canonical_json_sha256(raw_market)
        stored_sha256 = win.get('raw_market_sha256')
        if stored_sha256 is not None and stored_sha256 != raw_sha256:
            raise ValueError('settlement cached raw market hash mismatch')
        if raw_market.get('closed') is not True:
            raise ValueError('settlement raw market is not closed')
        raw_cond = raw_market.get('conditionId', raw_market.get('condition_id'))
        if raw_cond is not None and raw_cond != cond:
            raise ValueError('settlement raw market condition mismatch')
        if _raw_market_winners(raw_market) != {
                'yes': bool(win['yes']), 'no': bool(win['no'])}:
            raise ValueError('settlement raw market winner mismatch')
    py, pn = (1.0 if win['yes'] else 0.0), (1.0 if win['no'] else 0.0)
    payout = pos['yes']*py + pos['no']*pn
    cost = pos['yes_cost'] + pos['no_cost']
    meta = event_market_meta(st, cond, pos)
    raw_end = _raw_market_end(raw_market) if raw_market is not None else None
    if raw_end is not None:
        if meta.get('end') not in (None, raw_end):
            raise ValueError('settlement raw market end conflicts with position')
        meta['end'] = raw_end
    end = meta.get('end')
    resolution = dict(
        cond=cond, yes=bool(win['yes']), no=bool(win['no']),
        source='polymarket_clob_markets', closed=True,
        endDate=end,
        tokens=[dict(outcome='yes', winner=bool(win['yes'])),
                dict(outcome='no', winner=bool(win['no']))])
    if raw_sha256 is not None:
        resolution['raw_market_sha256'] = raw_sha256
    resolution_sha256 = _resolution_sha256(
        cond, bool(win['yes']), bool(win['no']),
        'polymarket_clob_markets', end=end,
        raw_market_sha256=raw_sha256)
    winner = 'yes' if win['yes'] else 'no'
    st['cash'] += payout
    st['realized'] += payout - cost
    event_ts = int(time.time())
    event = dict(ev='settle', ts=event_ts, cond=cond,
        yes=pos['yes'], no=pos['no'], payout=payout,
        pnl=payout - cost, winner=winner,
        resolution_yes=bool(win['yes']), resolution_no=bool(win['no']),
        resolution_source='polymarket_clob_markets',
        resolution_sha256=resolution_sha256,
        resolution_tokens=resolution['tokens'],
        resolution_provenance=('clob_market_response' if raw_market is not None
                               else 'legacy_cache'),
        **meta)
    if raw_market is not None:
        event['resolution_raw_market'] = raw_market
        event['resolution_raw_market_sha256'] = raw_sha256
    events_fh.write(json.dumps(event) + '\n')
    pos['yes'] = pos['no'] = pos['yes_cost'] = pos['no_cost'] = 0.0
    # Mark the condition as resolved-and-settled HERE.  A zeroed position
    # otherwise disappears from every position scan -- including
    # post_settle's threshold, which would then never reach its 80% because
    # resolutions keep leaving the cohort the moment they land (settle).
    pos['settled'] = {'yes': bool(win['yes']), 'ts': int(time.time())}
    return 1


# ---------------------------------------------------------------- quotes
def highest_only_filter(uni, tok, vol, tick):
    """Keep only highest-temperature markets; preserve tok['_end'] metadata."""
    keep = {r['conditionId'] for r in uni
            if 'highest-temperature' in (r.get('slug') or '')}
    out_tok = {c: v for c, v in tok.items() if c in keep}
    if '_end' in tok:
        out_tok['_end'] = tok['_end']
    return (out_tok, {c: v for c, v in vol.items() if c in keep},
            {c: v for c, v in tick.items() if c in keep})


def make_quotes(books, tok, vol, pys, st, tick=None, gate=None):
    gate = GATE if gate is None else gate
    now = time.time()
    inv = {c: (p['yes'], p['no'],
               (p['yes_cost'] / p['yes'] if p['yes'] else 0.0),
               (p['no_cost'] / p['no'] if p['no'] else 0.0),
               ((now - float(p.get('yes_ts') or now)) / 3600.0
                if p['yes'] else 0.0),
               ((now - float(p.get('no_ts') or now)) / 3600.0
                if p['no'] else 0.0))
           for c, p in st['positions'].items() if p['yes'] or p['no']}
    out = []
    _city_re = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')
    for cond, b in books.items():
        t = tok.get(cond)
        if not t: continue
        if CFG.get('exclude_threshold') and is_threshold_slug(b.get('slug', '')):
            continue
        end_iso = (st.get('_end') or {}).get(cond)
        maxh = CFG.get('max_hours_to_end')
        minh = CFG.get('min_hours_to_end')
        late = CFG.get('late_size')
        mid = CFG.get('mid_size')
        hours_to_end = None
        if (maxh is not None or minh is not None or late or mid
                or CFG.get('premium_max_hours') is not None):
            if not end_iso: continue
            hours_to_end = (end_epoch(end_iso) - now) / 3600.0
            if maxh is not None and hours_to_end > maxh: continue
            if minh is not None and hours_to_end < minh: continue
        tol = CFG.get('stable_3h_tol')
        if tol is not None:
            hist = (st.get('_mid_hist') or {}).get(cond) or []
            if not hist: continue
            hours = float(CFG.get('stable_hours') or 3.0)
            target = time.time() - hours * 3600
            best = min(hist, key=lambda x: abs(x[0] - target))
            if abs(best[0] - target) > 900: continue
            try:
                cur = (float(b['no_bid']) + float(b['no_ask'])) / 2.0
            except Exception:
                continue
            if abs(cur - float(best[1])) > float(tol): continue
        if CFG.get('nontoxic'):
            hist = (st.get('_mid_hist') or {}).get(cond) or []
            if not hist: continue
            now = time.time()

            def _sample(h):
                target = now - h
                best = min(hist, key=lambda x: abs(x[0] - target))
                return best[1] if abs(best[0] - target) <= 900 else None

            m1, m3 = _sample(3600), _sample(3 * 3600)
            if m1 is None or m3 is None: continue
            try:
                cur = (float(b['no_bid']) + float(b['no_ask'])) / 2.0
            except Exception:
                continue
            mom1, mom3 = cur - m1, cur - m3
            if mom1 > 0.02 or mom3 > 0.05 or mom3 < -0.05: continue
        if CFG.get('reward_size_only') and cond not in (CFG.get('size_map') or {}):
            continue
        if gate and cond not in pys: continue
        if CFG.get('exclude_cities'):
            m = _city_re.search(b.get('slug', '') or '')
            if m and m.group(1) in CFG['exclude_cities']:
                continue
        band = CFG.get('contested_band')
        if gate and band and pys.get(cond) is not None and                 not (band[0] <= pys[cond] <= band[1]):
            continue
        # The order grid is the exchange/universe tick, not a possibly stale
        # book tick.  During a tick migration the two can differ; pricing the
        # base quote on the book tick while ladder_order_rows labels it with
        # the universe tick produces off-grid maker orders (caught by
        # audit_replay).  Prefer the causal universe tick and use the book tick
        # only as a fallback when the universe has no value.
        order_tick = (tick or {}).get(cond) or b.get('tick') or 0.001
        row = dict(conditionId=cond, bucket=b.get('slug', '')[-24:], yes_token=t[0], no_token=t[1],
                   tick=order_tick,
                   yes_bid=b['yes_bid'], yes_ask=b['yes_ask'], no_bid=b['no_bid'], no_ask=b['no_ask'],
                   yes_bid_sz=b.get('yes_bid_sz', 0), no_bid_sz=b.get('no_bid_sz', 0),
                   vol24=vol.get(cond, 0), p_yes=pys.get(cond),
                   hours_to_end=hours_to_end)
        mid = (row['yes_bid'] + row['yes_ask']) / 2
        yo, no, edge = quote_bucket(row, CFG, inv.get(cond), pys.get(cond), p_alt=mid)
        max_depth = CFG.get('max_touch_depth')
        if max_depth is not None:
            if (yo and float(yo['price']) <= float(row['yes_bid']) + 1e-9
                    and float(row.get('yes_bid_sz') or 0) > float(max_depth)):
                yo = None
            if (no and float(no['price']) <= float(row['no_bid']) + 1e-9
                    and float(row.get('no_bid_sz') or 0) > float(max_depth)):
                no = None
        if not yo and not no: continue
        # rank by edge * flow weight: capital should sit where takers actually trade
        import math as _m
        score = edge * _m.sqrt((vol.get(cond, 0) or 0) + 100.0)
        out.append((score, cond, yo, no))
    out.sort(key=lambda z: -z[0])
    out = out[:CFG['max_quotes']]
    # notional cap over TOTAL exposure = existing inventory cost + new quotes
    inv_cost = sum(p['yes_cost'] + p['no_cost'] for p in st['positions'].values())
    budget = max(0.0, CFG['max_exposure'] - inv_cost)
    kept, used = [], 0.0
    for edge, cond, yo, no in out:
        cost = sum(o['price'] * o['size'] for o in (yo, no) if o)
        if used + cost > budget: continue
        used += cost; kept.append((edge, cond, yo, no))
    return kept

def main():
    global SHADOW, BOOKS_FILE, EMPTY_BOOKS_FILE, PRINTS_FILES, UNI_FILE, GATE
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=float, default=1440)
    ap.add_argument('--cycle', type=int, default=90)
    ap.add_argument('--book-keep', type=int, default=900)
    ap.add_argument('--state-dir', default=SHADOW, help='where state/events live (for A/B runs)')
    ap.add_argument('--value-gate', action='store_true',
                    help='only bid legs priced at/below the weather fair value (A/B test)')
    ap.add_argument('--exclude-cities', default='',
                    help='comma list of city slugs to skip (C6 A/B, e.g. atlanta,shenzhen)')
    ap.add_argument('--reward-size', action='store_true',
                    help='C6: quote size = max(cfg, rewardsMinSize) on reward-pool markets')
    ap.add_argument('--reward-size-max', type=float, default=200)
    ap.add_argument('--books-file', default=BOOKS_FILE,
                    help='book tape (non-weather arms point at their own file)')
    ap.add_argument('--empty-books-file', default=None,
                    help='sidecar of empty/unquotable book tombstones; '
                         'defaults next to --books-file')
    ap.add_argument('--prints-files', default=','.join(PRINTS_FILES),
                    help='comma list of print tapes to replay fills from')
    ap.add_argument('--universe-file', default=UNI_FILE)
    ap.add_argument('--no-weather-gate', action='store_true',
                    help='quote every universe market (no p_yes gating) -- C1 step 2')
    ap.add_argument('--min-edge', type=float, default=None,
                    help='override CFG min_edge (C6 variant)')
    ap.add_argument('--min-vol24', type=float, default=None,
                    help='minimum reported 24h volume for a quoted bucket')
    ap.add_argument('--contested-band', default='',
                    help="C6: only quote buckets with lo<=p_yes<=hi, e.g. 0.15,0.85")
    ap.add_argument('--max-exposure', type=float, default=None,
                    help='override CFG max_exposure (C6 half-capital variant)')
    ap.add_argument('--max-event-exposure', type=float, default=None,
                    help='cap inventory cost per city-date event (e.g. 500)')
    ap.add_argument('--size', type=float, default=None,
                    help='override CFG max quote size (target-address size test)')
    ap.add_argument('--ladder', type=int, default=0,
                    help='extra deeper price levels per quote (0=one level)')
    ap.add_argument('--ladder-budget', action='store_true',
                    help='cap total resting notional across base and ladder '
                         'levels, matching live.intents_from')
    ap.add_argument('--highest-only', action='store_true',
                    help='quote only highest-temperature markets (the target '
                         'account sample is 100%% highest-temperature)')
    ap.add_argument('--max-spread', type=float, default=None,
                    help='C8: only quote buckets whose yes bid-ask spread <= this '
                         '(tight-book test; default CFG 0.15)')
    ap.add_argument('--fav-size', type=float, default=None,
                    help='C10: quote size for the leg priced >= fav-size-min '
                         '(default 0.90; target desk uses median 8 there vs 5)')
    ap.add_argument('--improve', type=int, default=None,
                    help='C17: ticks relative to the touch (default 1). 0=join; '
                         'negative=rest below it (deep-quote A/B).')
    ap.add_argument('--fav-size-min', type=float, default=None,
                    help='C16: price floor for fav-size (default 0.90; use 0.70 '
                         'to also size up the profitable 0.7-0.9 NO insurance leg)')
    ap.add_argument('--premium-size', type=float, default=None,
                    help='cap INITIATION size at/above --premium-size-min; '
                         'long-horizon data supports 0.80-0.90 > 0.90-0.95')
    ap.add_argument('--premium-size-min', type=float, default=None,
                    help='price floor for --premium-size (default 0.90)')
    ap.add_argument('--premium-max-hours', type=float, default=None,
                    help='only INITIATE the premium band inside this many hours '
                         'to close; lower-band quotes are unaffected')
    ap.add_argument('--max-yes-mid', type=float, default=None,
                    help='C12: never quote a bucket whose YES mid is above this '
                         '(the target desk trades 0%% of shares above YES 0.7; '
                         'quoting high-YES buckets leaves toxic cheap-NO residual).')
    ap.add_argument('--max-quotes', type=int, default=None,
                    help='C20: max buckets quoted per cycle (default 250).')
    ap.add_argument('--min-mid', type=float, default=None,
                    help='C27: skip buckets whose YES mid is below this (whole-bucket floor)')
    ap.add_argument('--min-yes-mid', type=float, default=None,
                    help='C14: never INITIATE the YES leg below this YES mid '
                         '(e.g. 0.10); pair completion is still allowed.')
    ap.add_argument('--min-leg-price', type=float, default=None,
                    help='C19: never INITIATE a leg below this price (e.g. 0.60); '
                         'clean settlement data says <0.6 legs are negative EV.')
    ap.add_argument('--max-leg-price', type=float, default=None,
                    help='C33: never INITIATE a leg above this price (e.g. 0.95); '
                         '0.95-1.00 only earns +2.67c/sh vs +6.10c at 0.90-0.95.')
    ap.add_argument('--stable-3h', type=float, default=None,
                    help='C37: only INITIATE when |NO mid now - NO mid 3h ago| <= this '
                         '(e.g. 0.01).  Requires 3h of _mid_hist warm-up.')
    ap.add_argument('--stable-hours', type=float, default=3.0,
                    help='lookback hours for --stable-3h (default 3; research knob)')
    ap.add_argument('--prewarm-mid', action='store_true',
                    help='load data/state/prewarm_mid_hist.json at startup so '
                         'stable-3h can quote immediately after a restart')
    ap.add_argument('--max-no-spread', type=float, default=None,
                    help='C37: skip buckets whose NO bid-ask spread exceeds this '
                         '(e.g. 0.02)')
    ap.add_argument('--max-touch-depth', type=float, default=None,
                    help='research: skip a join quote when the recorded touch '
                         'depth ahead exceeds this share count')
    ap.add_argument('--nontoxic', action='store_true',
                    help='C38: skip favorites whose NO mid rose >2c in 1h, rose >5c '
                         'in 3h, or fell >5c in 3h (needs 3h warm-up)')
    ap.add_argument('--exclude-threshold', action='store_true',
                    help='skip or-higher/or-below temperature buckets; exact and '
                         'between-range buckets remain eligible')
    ap.add_argument('--hedge-yes', action='store_true',
                    help='when holding NO, rest a passive YES bid at the highest '
                         'price that still locks min_edge (target-style completion)')
    ap.add_argument('--hedge-yes-max-no', type=float, default=None,
                    help='only hedge a held NO when its average entry price is '
                         'at or below this level')
    ap.add_argument('--min-hours-to-end', type=float, default=None,
                    help='C31: only quote markets at least this many hours before close.')
    ap.add_argument('--max-hours-to-end', type=float, default=None,
                    help='C31: only quote markets within this many hours of close '
                         '(tape: favourites bought at 6h/3h beat 24h/12h).')
    ap.add_argument('--late-size', type=float, default=None,
                    help='near-expiry size boost (capped by premium/favourite sizes)')
    ap.add_argument('--late-hours', type=float, default=12.0,
                    help='lookback for --late-size (default 12h)')
    ap.add_argument('--mid-size', type=float, default=None,
                    help='research: quote at least this size inside the '
                         'mid-hours window (default off)')
    ap.add_argument('--mid-hours-lo', type=float, default=9.0,
                    help='mid-horizon lower bound in hours to expiry (default 9)')
    ap.add_argument('--mid-hours-hi', type=float, default=12.0,
                    help='mid-horizon upper bound in hours to expiry (default 12)')
    ap.add_argument('--pair-complete-at-cap', action='store_true',
                    help='C24: lift a held-leg completion quote to the highest '
                         'maker price that still locks min_edge, instead of '
                         'leaving it at the far-away touch.')
    ap.add_argument('--no-pair-completion', action='store_true',
                    help='research: do not re-enable the opposite leg after an '
                         'initiation fill; the position stays single-leg')
    ap.add_argument('--flatten-naked', action='store_true',
                    help='sell residual naked shares at the touch bid each cycle '
                         'instead of holding them to settlement (target failure mode)')
    ap.add_argument('--flatten-min', type=float, default=1.0,
                    help='minimum naked shares to flatten (default 1)')
    ap.add_argument('--flatten-max-loss-frac', type=float, default=None,
                    help='skip flattening if (avg-bid)/avg exceeds this fraction '
                         '(avoid dumping only the worst marks)')
    ap.add_argument('--flatten-grace', type=float, default=900,
                    help='seconds a bucket must stay one-sided before flattening '
                         '(lets pairs complete across cycles; default 900)')
    ap.add_argument('--flatten-max-entry', type=float, default=None,
                    help='only flatten legs whose avg entry price <= this (e.g. 0.5); '
                         'hold expensive favourites that likely redeem at $1')
    ap.add_argument('--complete-naked', action='store_true',
                    help='before flattening, complete one-sided positions into a pair '
                         'by taking the opposite leg at its ask when it locks min_edge')
    ap.add_argument('--queue', action='store_true',
                    help='FIFO model: a print must first consume the touch depth '
                         'recorded at quote time before it can fill us')
    ap.add_argument('--queue-mult', type=float, default=1.0,
                    help='stress multiplier for FIFO depth at/below the touch')
    ap.add_argument('--sticky', action='store_true',
                    help='carry remaining size and FIFO queue position when the '
                         'same (condition, leg, price, size) quote persists')
    ap.add_argument('--min-p-side', type=float, default=None,
                    help='C11: dead-leg filter.  Do not quote a leg unless the '
                         'model (and market mid) put it at least this far from 0. '
                         'e.g. 0.08 skips near-certain losers without value-gating '
                         'the whole book.')
    ap.add_argument('--fav-improve-frac', type=float, default=None,
                    help='C7: bid the leg priced >0.5 this fraction of the way '
                         'from touch to mid (0=off; e.g. 0.5).  Fixes the '
                         'cheap-leg-only fill mix vs the target desk.')
    a = ap.parse_args()
    SHADOW = a.state_dir
    BOOKS_FILE = a.books_file
    EMPTY_BOOKS_FILE = book_tape.resolve_empty_path(
        a.books_file, a.empty_books_file)
    PRINTS_FILES = [f.strip() for f in a.prints_files.split(',') if f.strip()]
    UNI_FILE = a.universe_file
    GATE = not a.no_weather_gate
    os.makedirs(SHADOW, exist_ok=True)
    if acquire_state_lock() is None:
        print(f"REFUSED: another paper process holds {SHADOW}/state.lock",
              flush=True)
        raise SystemExit(2)
    if not GATE:
        print(f"no-weather-gate: quoting all markets in {UNI_FILE} "
              f"(books {BOOKS_FILE}, prints {PRINTS_FILES})", flush=True)
    if a.min_edge is not None:
        CFG['min_edge'] = a.min_edge
        print(f"min_edge = {a.min_edge}", flush=True)
    if a.min_vol24 is not None:
        CFG['min_vol24'] = a.min_vol24
        print(f"min_vol24 = {a.min_vol24}", flush=True)
    if a.fav_improve_frac is not None:
        CFG['fav_improve_frac'] = a.fav_improve_frac
        print(f"fav_improve_frac = {a.fav_improve_frac}", flush=True)
    if a.fav_size is not None:
        CFG['fav_size'] = a.fav_size
        print(f"fav_size = {a.fav_size}", flush=True)
    if a.fav_size_min is not None:
        CFG['fav_size_min'] = a.fav_size_min
        print(f"fav_size_min = {a.fav_size_min}", flush=True)
    if a.premium_size is not None:
        CFG['premium_size'] = a.premium_size
        print(f"premium_size = {a.premium_size}", flush=True)
    if a.premium_size_min is not None:
        CFG['premium_size_min'] = a.premium_size_min
        print(f"premium_size_min = {a.premium_size_min}", flush=True)
    if a.premium_max_hours is not None:
        CFG['premium_max_hours'] = a.premium_max_hours
        print(f"premium_max_hours = {a.premium_max_hours}", flush=True)
    if a.improve is not None:
        CFG['improve'] = a.improve
        print(f"improve = {a.improve}", flush=True)
    if a.min_p_side is not None:
        CFG['min_p_side'] = a.min_p_side
        print(f"min_p_side = {a.min_p_side}", flush=True)
    if a.max_yes_mid is not None:
        CFG['max_mid'] = a.max_yes_mid
        print(f"max_yes_mid = {a.max_yes_mid}", flush=True)
    if a.max_quotes is not None:
        CFG['max_quotes'] = a.max_quotes
        print(f"max_quotes = {a.max_quotes}", flush=True)
    if a.min_yes_mid is not None:
        CFG['min_yes_mid'] = a.min_yes_mid
    if getattr(a, 'min_mid', None) is not None:
        CFG['min_mid'] = a.min_mid
        print(f"min_mid = {a.min_mid}", flush=True)
        print(f"min_yes_mid = {a.min_yes_mid}", flush=True)
    if a.min_leg_price is not None:
        CFG['min_leg_price'] = a.min_leg_price
        print(f"min_leg_price = {a.min_leg_price}", flush=True)
    if a.max_leg_price is not None:
        CFG['max_leg_price'] = a.max_leg_price
        print(f"max_leg_price = {a.max_leg_price}", flush=True)
    if a.stable_3h is not None:
        CFG['stable_3h_tol'] = a.stable_3h
        print(f"stable_3h_tol = {a.stable_3h}", flush=True)
    CFG['stable_hours'] = a.stable_hours
    print(f"stable_hours = {a.stable_hours}", flush=True)
    if a.max_no_spread is not None:
        CFG['max_no_spread'] = a.max_no_spread
        print(f"max_no_spread = {a.max_no_spread}", flush=True)
    if a.max_touch_depth is not None:
        CFG['max_touch_depth'] = a.max_touch_depth
        print(f"max_touch_depth = {a.max_touch_depth}", flush=True)
    if a.nontoxic:
        CFG['nontoxic'] = True
        print("nontoxic ON (1h >+2c / 3h >+5c / 3h <-5c skipped)", flush=True)
    if a.exclude_threshold:
        CFG['exclude_threshold'] = True
        print("exclude_threshold ON (or-higher/or-below skipped)", flush=True)
    if a.hedge_yes:
        CFG['hedge_yes'] = True
        print("hedge_yes ON (passive YES completion at 1-NO_avg-min_edge)", flush=True)
    if a.hedge_yes_max_no is not None:
        CFG['hedge_yes_max_no'] = a.hedge_yes_max_no
        print(f"hedge_yes_max_no = {a.hedge_yes_max_no}", flush=True)
    if a.min_hours_to_end is not None:
        CFG['min_hours_to_end'] = a.min_hours_to_end
        print(f"min_hours_to_end = {a.min_hours_to_end}", flush=True)
    if a.max_hours_to_end is not None:
        CFG['max_hours_to_end'] = a.max_hours_to_end
        print(f"max_hours_to_end = {a.max_hours_to_end}", flush=True)
    if a.late_size is not None:
        CFG['late_size'] = a.late_size
        CFG['late_hours'] = a.late_hours
        print(f"late_size = {a.late_size} within {a.late_hours}h", flush=True)
    if a.mid_size is not None:
        CFG['mid_size'] = a.mid_size
        CFG['mid_hours_lo'] = a.mid_hours_lo
        CFG['mid_hours_hi'] = a.mid_hours_hi
        print(f"mid_size = {a.mid_size} for {a.mid_hours_lo:g}-"
              f"{a.mid_hours_hi:g}h to expiry", flush=True)
    if a.pair_complete_at_cap:
        CFG['pair_complete_at_cap'] = True
        print("pair_complete_at_cap = True", flush=True)
    if a.no_pair_completion:
        CFG['no_pair_completion'] = True
        print("no_pair_completion = True", flush=True)
    if getattr(a, 'flatten_naked', False):
        CFG['flatten_naked'] = True
        CFG['flatten_min'] = a.flatten_min
        CFG['flatten_max_loss_frac'] = a.flatten_max_loss_frac
        CFG['flatten_grace'] = a.flatten_grace
        CFG['flatten_max_entry'] = a.flatten_max_entry
        print(f"flatten_naked ON (min={a.flatten_min}, grace={a.flatten_grace}s, "
              f"max_entry={a.flatten_max_entry}, max_loss_frac={a.flatten_max_loss_frac})", flush=True)
    if getattr(a, 'complete_naked', False):
        CFG['complete_naked'] = True
        print("complete_naked ON (complete pairs via taker before flattening)", flush=True)
    if a.queue:
        CFG['queue'] = True
        CFG['queue_mult'] = a.queue_mult
        print(f"queue ON (FIFO touch depth x{a.queue_mult:g})", flush=True)
    if a.sticky:
        CFG['sticky'] = True
        print("sticky ON (unchanged quote keeps remaining/queue position)", flush=True)
    if a.max_spread is not None:
        CFG['max_spread'] = a.max_spread
        print(f"max_spread = {a.max_spread}", flush=True)
    if a.contested_band:
        lo, hi = (float(x) for x in a.contested_band.split(','))
        CFG['contested_band'] = (lo, hi)
        print(f"contested_band = [{lo}, {hi}]", flush=True)
    if a.max_exposure is not None:
        CFG['max_exposure'] = a.max_exposure
        print(f"max_exposure = ${a.max_exposure}", flush=True)
    if a.max_event_exposure is not None:
        CFG['max_event_exposure'] = a.max_event_exposure
        print(f"max_event_exposure = ${a.max_event_exposure}", flush=True)
    if a.size is not None:
        CFG['size'] = a.size
        print(f"quote size = {a.size:.1f} shares", flush=True)
    if a.ladder:
        CFG['ladder'] = max(0, int(a.ladder))
        print(f"ladder levels = {CFG['ladder']}", flush=True)
    if a.ladder_budget:
        CFG['ladder_budget'] = True
        print("ladder budget ON (base levels first, all levels capped)", flush=True)
    if a.value_gate:
        CFG['value_gate'] = True
        print("value_gate ON: only bid a leg priced <= weather fair value")
    if a.exclude_cities:
        CFG['exclude_cities'] = {c.strip() for c in a.exclude_cities.split(',') if c.strip()}
        print(f"exclude_cities ON: {sorted(CFG['exclude_cities'])}")
    if a.reward_size:
        CFG['size_map'] = build_size_map(a.reward_size_max)
        CFG['reward_size_max'] = a.reward_size_max
        CFG['reward_size_only'] = True
        print(f"reward_size ON: {len(CFG['size_map'])} markets get size=rewardsMinSize")

    st = load_state()
    mark_generation_start(st)
    stale = expire_stale_intervals(st, cycle=a.cycle)
    if stale:
        print(f'stale intervals expired after gap: {stale} '
              f'(gap {st.get("gap_seconds", 0)}s)', flush=True)
    if a.prewarm_mid:
        hist = load_prewarm_hist()
        if hist:
            st['_mid_hist'] = hist
            print(f"prewarm_mid: {len(hist)} conditions loaded", flush=True)
        else:
            print('prewarm_mid: file missing, stale, or invalid; '
                  'waiting for live history', flush=True)
    from asset_index import open_index
    st['_amap'] = open_index()

    kind, n = reconcile_events_file(st)
    if kind != 'ok':
        print(f"events WAL reconcile: {kind} ({n} bytes)", flush=True)
    seeded = seed_processed_prints(st)
    if seeded:
        print(f"processed_prints seeded: {seeded}", flush=True)

    ev = open(events_path(), 'a')
    print(f"shadow desk starting; cycle {a.cycle}s, state cycle {st['cycle']}", flush=True)
    t_end = time.time() + a.minutes * 60
    while time.time() < t_end and not STOP:
        t0 = time.time()
        st['cycle'] += 1
        books_new = tail_book_rows(st)
        print_rows = []
        for pf in PRINTS_FILES:
            key = os.path.basename(pf)
            rows_pf, st['offsets'][key] = tail_jsonl(pf, st['offsets'].get(key, 0))
            print_rows.extend(rows_pf)
        seen = set(tuple(k) for k in st['recent_keys'])
        prints = []
        for p in print_rows:
            k = (p.get('ts'), p.get('cond'), p.get('asset'), p.get('price'),
                 p.get('size'), p.get('side'), p.get('wallet'))
            if k in seen: continue
            seen.add(k); st['recent_keys'].append(list(k))
            prints.append(p)
        now_book = time.time()
        books = latest_books(books_new, st, a.book_keep)
        update_mid_hist(st, books, now_book)

        fills = process_prints(prints, st, ev, now_book)
        merged = do_merges(st, ev)
        completed = complete_naked(st, ev, books, CFG, now_book)
        if completed:
            merged += do_merges(st, ev)
        flattened = flatten_naked(st, ev, books, CFG, now_book)
        # close previous intervals, open new ones
        for iv in st['intervals']:
            if iv['t1'] is None: iv['t1'] = int(now_book)
        st['intervals'] = [iv for iv in st['intervals'] if iv['t1'] > now_book - 7200]
        sticky_prev = {}
        if CFG.get('sticky'):
            for iv in st['intervals']:
                if iv.get('t1') == int(now_book) and iv.get('remaining', 0) > 1e-9:
                    key = (iv['cond'], iv['leg'], iv['price'],
                           round(float(iv.get('size') or 0), 6))
                    sticky_prev[key] = iv
        uni, tok, vol, tick = load_universe()
        if a.highest_only:
            tok, vol, tick = highest_only_filter(uni, tok, vol, tick)
        # _end must be sticky AND persisted: a market disappears from the
        # universe at its endDate, exactly when settle() still needs its date.
        st['_end'] = merge_ends(st.get('_end'), tok.get('_end'))
        missing = [c for c, p in st['positions'].items()
                   if 'end' not in p and (p.get('yes', 0) > 1e-9 or p.get('no', 0) > 1e-9)]
        if missing:
            st['_end'] = merge_ends(st['_end'], historical_ends(missing))
        freeze_ends(st, st['_end'])
        if st['cycle'] % 10 == 1:
            st['_amap'].update_rows(uni)
        # Refresh EVERY cycle for the reward arm: a new gamma payload can
        # change rewardsMinSize at any moment, and even a 10-cycle (~15min)
        # window left size-20 quotes below a raised cutoff (2026-10-19 Milan;
        # 2026-10-20 Singapore/Wuhan).  load_reward_meta costs ~2.8s against a
        # 90s cycle (~3%), which is acceptable for this research arm.
        if CFG.get('reward_size_max'):
            CFG['size_map'] = build_size_map(CFG['reward_size_max'])
            if st['cycle'] % 10 == 1:
                print(f"[cycle {st['cycle']}] reward size_map refreshed: "
                      f"{len(CFG['size_map'])} markets", flush=True)
        pys, praw = (load_pyes() if GATE else ({}, {}))
        inv_cost = sum(p['yes_cost'] + p['no_cost'] for p in st['positions'].values())
        order_budget = (max(0.0, CFG['max_exposure'] - inv_cost)
                        if CFG.get('ladder_budget') else None)
        nq = 0
        for row in ladder_order_rows(make_quotes(books, tok, vol, pys, st, tick),
                                     tick, CFG.get('ladder', 0), order_budget,
                                     min_leg=CFG.get('min_leg_price')):
            cond, leg, px = row['cond'], row['leg'], row['price']
            _b = books.get(cond) or {}
            if leg == 'yes':
                _qbid, _qsz = _b.get('yes_bid'), _b.get('yes_bid_sz')
                _qask = _b.get('yes_ask')
            else:
                _qbid, _qsz = _b.get('no_bid'), _b.get('no_bid_sz')
                _qask = _b.get('no_ask')
            # Queue instrumentation (§62): record the REAL best bid/size at
            # quote time.  If q_bid == px we joined an existing level; if px is
            # below it, we created our own deeper level.
            ahead = 0.0
            if (CFG.get('queue') and _qbid is not None
                    and px <= float(_qbid) + 1e-9):
                ahead = float(_qsz or 0.0) * float(CFG.get('queue_mult') or 1.0)
            new_iv = dict(
                cond=cond, leg=leg, price=px, size=row['size'],
                remaining=row['size'], t0=int(now_book), t1=None,
                q_bid=_qbid, q_bid_sz=_qsz, q_ask=_qask,
                q_pyes=(None if pys.get(cond) is None
                        else round(float(pys[cond]), 4)),
                ahead=ahead)
            prev = sticky_prev.get((cond, leg, px,
                                    round(float(row['size']), 6)))
            if prev is not None:
                new_iv['remaining'] = float(prev.get('remaining', row['size']))
                new_iv['ahead'] = float(prev.get('ahead', ahead))
            st['intervals'].append(new_iv)
            nq += 1
        # Cache-only drain every cycle (free), network pass on the slower
        # rotation.  Without this the desk lagged hours behind resolutions
        # that the shared cache already knew (2026-10-19).
        settled = settle(st, ev, st['_end'], fetch=False)
        if st['cycle'] % 40 == 0:
            settled += settle(st, ev, st['_end'])

        inv_cost = sum(p['yes_cost'] + p['no_cost'] for p in st['positions'].values())
        inv_sz = sum(p['yes'] + p['no'] for p in st['positions'].values())
        # mark-to-model: value open inventory at market mid and at weather p_yes
        eq_mkt = eq_wx = st['cash']
        for cond, pos in st['positions'].items():
            if pos['yes'] <= 0 and pos['no'] <= 0: continue
            b = books.get(cond)
            pm = ((b['yes_bid'] + b['yes_ask']) / 2) if b else 0.5
            pw = pys.get(cond, 0.5)
            eq_mkt += pos['yes'] * pm + pos['no'] * (1 - pm)
            eq_wx  += pos['yes'] * pw + pos['no'] * (1 - pw)
        st['eq_mkt'] = round(eq_mkt, 2); st['eq_wx'] = round(eq_wx, 2)
        st['last_cycle_ts'] = int(time.time())
        # commit order matters (see reconcile_events_file): this cycle's events
        # must be ON DISK before the state that vouches for them is saved.
        ev.flush()
        st['ev_size'] = os.path.getsize(events_path())
        save_state(st)                      # save AFTER marks so state matches the heartbeat
        line = (f"[{time.strftime('%H:%M:%S')}] cycle {st['cycle']}: prints {len(prints)} "
                f"fills {len(fills)} merged {merged:.1f}sets completed {completed:.1f}sh flattened {flattened:.1f}sh quotes {nq} "
                f"cash {st['cash']:.2f} realized {st['realized']:.2f} inv_sz {inv_sz:.1f} "
                f"eq_mkt {eq_mkt:.2f} eq_wx {eq_wx:.2f} ({time.time()-t0:.1f}s)")
        print(line, flush=True)
        open(os.path.join(SHADOW, 'heartbeat.txt'), 'w').write(line + '\n')
        dt = time.time() - t0
        if dt < a.cycle: time.sleep(a.cycle - dt)
    close_open_intervals(st)
    ev.flush()
    st['ev_size'] = os.path.getsize(events_path())
    save_state(st)
    print("shadow desk stopped", flush=True)

if __name__ == '__main__':
    main()
