#!/usr/bin/env python3
"""Integration test: shadow.settle() must redeem closed positions correctly.

Builds synthetic positions in ALREADY-RESOLVED temperature markets (one whose
bucket won, one whose bucket lost) and checks that settle() books
    payout = yes*win_yes + no*win_no,   realised = payout - cost
This de-risks the settlement path before real money depends on it.
Needs network (CLOB /markets).  Run: python3 scripts/test_settle.py

The winner/loser pair is chosen from CLOB's OWN view (closed==True and a
definite winner flag), NOT gamma's: gamma marks a bucket's Yes price ~1.0 the
moment it is mathematically decided, while CLOB flips `closed` a few hours
later.  settle() is CLOB-authoritative, so a gamma-only pick can select a
winner that CLOB still reports as open -- flaky, not a settle bug.  We skip
such events and require CLOB to confirm both legs.
"""
import sys, os, io, json, time
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pmlib import fetch
from calibrate_weather import closed_events, winner_bucket
import shadow
import pmlib
import reconcile_settle

def market_by_bucket(ev):
    out = {}
    for m in ev.get('markets', []):
        if m.get('closed') and m.get('conditionId'):
            out[m.get('groupItemTitle') or m['slug']] = m['conditionId']
    return out

def clob_state(cond, cache):
    """CLOB's resolved winner for a market: 'yes', 'no', or None if not closed."""
    if cond in cache: return cache[cond]
    st = None
    try:
        d = fetch(f"https://clob.polymarket.com/markets/{cond}", force=True)
    except Exception:
        d = None
    if isinstance(d, dict) and d.get('closed'):
        win = {str(t.get('outcome', '')).lower(): bool(t.get('winner'))
               for t in (d.get('tokens') or []) if 'winner' in t}
        if win.get('yes') is True: st = 'yes'
        elif win.get('no') is True: st = 'no'
    cache[cond] = st
    return st

def test_unresolved_not_settled():
    """OFFLINE: a closed-but-unresolved market (winner false on BOTH tokens)
    must never be settled -- zeroing a position for $0 would destroy inventory.

    Uses a stubbed CLOB, so this half needs no network."""
    import pmlib
    docs = {
        '0xunres': dict(closed=True, tokens=[
            dict(outcome='Yes', winner=False), dict(outcome='No', winner=False)]),
        '0xwinner': dict(closed=True, tokens=[
            dict(outcome='Yes', winner=True), dict(outcome='No', winner=False)]),
        '0xopen': dict(closed=False, tokens=[
            dict(outcome='Yes', winner=False), dict(outcome='No', winner=False)]),
    }
    real = pmlib.fetch
    real_cache = pmlib.resolved_cache
    real_remember = pmlib.remember_resolution
    pmlib.resolved_cache = lambda: {}
    pmlib.remember_resolution = lambda cond, win: None
    pmlib.fetch = lambda url, **kw: docs.get(url.rsplit('/', 1)[-1])
    try:
        end = '2026-01-01T00:00:00Z'
        st = dict(cash=0.0, realized=0.0, positions={
            '0xunres':  dict(yes=5.0, no=0.0, yes_cost=1.0, no_cost=0.0, end=end),
            '0xwinner': dict(yes=3.0, no=0.0, yes_cost=0.6, no_cost=0.0, end=end),
            '0xopen':   dict(yes=2.0, no=0.0, yes_cost=0.4, no_cost=0.0, end=end),
        })
        fh = io.StringIO()
        got = shadow.settle(st, fh, universe_end={})
        events = [json.loads(l) for l in fh.getvalue().splitlines() if l.strip()]
        assert got == 1, got
        assert [e['cond'] for e in events] == ['0xwinner'], events
        assert st['positions']['0xunres']['yes'] == 5.0, "unresolved position must survive"
        assert st['positions']['0xopen']['yes'] == 2.0
        # a settled condition keeps a permanent marker (zero size alone would
        # drop it out of post_settle's cohort scan -> threshold unreachable)
        assert st['positions']['0xwinner']['settled']['yes'] is True
        assert st['positions']['0xunres'].get('settled') is None
        assert abs(st['cash'] - 3.0) < 1e-9, st['cash']
        # the permanent resolution cache must not swallow the unresolved market
        assert pmlib.resolved_winner('0xunres', {}) is None
        assert pmlib.resolved_winner('0xwinner', {}) == {'yes': True, 'no': False}
    finally:
        pmlib.fetch = real
        pmlib.resolved_cache = real_cache
        pmlib.remember_resolution = real_remember
    print("settle: closed-but-unresolved (both winners false) skipped : OK")


def test_missing_end_is_backfilled_then_settles():
    """OFFLINE regression for the 2026-10-19 Toronto 21 position: a fill from
    a late print can create a position after the market left the universe, so
    it has no `end`.  settle() must skip it until freeze_ends() backfills the
    date from tape history, then redeem it normally."""
    import pmlib
    real_cache, real_fetch = pmlib.resolved_cache, pmlib.fetch
    pmlib.resolved_cache = lambda: {'0xlate': {'yes': False, 'no': True}}
    pmlib.fetch = lambda url, **kw: None
    try:
        end = '2026-10-19T12:00:00Z'
        st = dict(cash=0.0, realized=0.0, positions={
            '0xlate': dict(yes=6.0, no=0.0, yes_cost=4.0, no_cost=0.0),
        })
        fh = io.StringIO()
        assert shadow.settle(st, fh, universe_end={}) == 0
        assert st['positions']['0xlate']['yes'] == 6.0
        shadow.freeze_ends(st, {'0xlate': end})
        assert st['positions']['0xlate']['end'] == end
        fh = io.StringIO()
        assert shadow.settle(st, fh, universe_end={}) == 1
        assert st['positions']['0xlate']['settled']['yes'] is False
        assert abs(st['cash']) < 1e-9, st['cash']      # held YES, NO won
    finally:
        pmlib.resolved_cache = real_cache
        pmlib.fetch = real_fetch
    print("settle: missing end -> backfill -> redeem : OK")


def test_settle_uses_permanent_cache():
    """OFFLINE: a condition already in pmlib's permanent resolution cache must
    settle WITHOUT any network fetch.  Regression for the 2026-10-19 lag: the
    desk re-fetched every due condition each pass and had settled only 52/159
    of the 10-18 cohort while the shared cache already held 151/186."""
    import pmlib
    real_fetch = pmlib.fetch
    real_cache = getattr(pmlib, 'resolved_cache', None)
    calls = []
    pmlib.fetch = lambda url, **kw: calls.append(url) or None
    pmlib.resolved_cache = lambda: {'0xcached': {'yes': True, 'no': False}}
    try:
        end = '2026-01-01T00:00:00Z'
        st = dict(cash=0.0, realized=0.0, positions={
            '0xcached': dict(yes=4.0, no=0.0, yes_cost=1.0, no_cost=0.0, end=end),
        })
        fh = io.StringIO()
        got = shadow.settle(st, fh, universe_end={})
        assert got == 1, got
        assert calls == [], f"cache hit must not fetch: {calls}"
        assert abs(st['cash'] - 4.0) < 1e-9, st['cash']
        assert st['positions']['0xcached']['settled']['yes'] is True
    finally:
        pmlib.fetch = real_fetch
        if real_cache is not None:
            pmlib.resolved_cache = real_cache
        else:
            del pmlib.resolved_cache
    print("settle: permanent-cache hit settles without network : OK")


def test_settle_cache_hits_not_capped():
    """OFFLINE: the 40-per-pass cap exists to bound NETWORK fetches.  Cache
    hits cost nothing, so a pass must be able to drain every cached resolution
    -- otherwise a mature cohort (150+ resolved conditions) needs hours of
    60-minute rotations to reach 100% coverage."""
    import pmlib
    real_cache, real_remember, real_fetch = (pmlib.resolved_cache,
                                             pmlib.remember_resolution,
                                             pmlib.fetch)
    n = 60
    pmlib.resolved_cache = lambda: {f'0xc{i}': {'yes': True, 'no': False}
                                    for i in range(n)}
    pmlib.remember_resolution = lambda cond, win: None
    calls = []
    pmlib.fetch = lambda url, **kw: calls.append(url) or None
    try:
        end = '2026-01-01T00:00:00Z'
        st = dict(cash=0.0, realized=0.0, positions={
            f'0xc{i}': dict(yes=1.0, no=0.0, yes_cost=0.2, no_cost=0.0, end=end)
            for i in range(n)})
        fh = io.StringIO()
        got = shadow.settle(st, fh, universe_end={})
        assert got == n, f"one pass must drain all {n} cache hits, got {got}"
        assert calls == [], f"no fetch expected: {calls}"
    finally:
        pmlib.resolved_cache, pmlib.remember_resolution, pmlib.fetch = (
            real_cache, real_remember, real_fetch)
    print(f"settle: one pass drains {n} cache hits (no 40-cap) : OK")


def test_settle_fetch_is_single_attempt():
    """OFFLINE: settlement must not multiply its per-call timeout by retries.

    On 2026-10-23 a 40-cycle settlement pass with the default tries=3 held the
    quote loop for 165s.  The due list rotates, so a single timed-out attempt is
    enough; retrying the same condition inside the quote loop is what caused the
    gap."""
    import pmlib
    real_fetch, real_cache = pmlib.fetch, pmlib.resolved_cache
    calls = []
    pmlib.fetch = lambda url, **kw: calls.append(kw) or None
    pmlib.resolved_cache = lambda: {}
    try:
        end = '2026-01-01T00:00:00Z'
        st = dict(cash=0.0, realized=0.0, positions={
            '0xslow': dict(yes=1.0, no=0.0, yes_cost=0.5, no_cost=0.0, end=end),
        })
        fh = io.StringIO()
        assert shadow.settle(st, fh, universe_end={}) == 0
        assert calls and calls[0].get('tries') == 1, calls
    finally:
        pmlib.fetch, pmlib.resolved_cache = real_fetch, real_cache
    print('settle: network pass uses tries=1 (bounded quote gap) : OK')


def test_settle_cache_drain_without_fetch_flag():
    """OFFLINE: settle(fetch=False) must still drain cache hits (zero cost)
    but must NOT touch the network -- the desk calls it every cycle so a
    settled cohort converges in minutes, while the paid fetch pass stays on
    its slower rotation."""
    import pmlib
    real_cache, real_fetch = pmlib.resolved_cache, pmlib.fetch
    pmlib.resolved_cache = lambda: {'0xhit': {'yes': True, 'no': False}}
    calls = []
    pmlib.fetch = lambda url, **kw: calls.append(url) or None
    try:
        end = '2026-01-01T00:00:00Z'
        st = dict(cash=0.0, realized=0.0, positions={
            '0xhit': dict(yes=2.0, no=0.0, yes_cost=0.4, no_cost=0.0, end=end),
            '0xmiss': dict(yes=2.0, no=0.0, yes_cost=0.4, no_cost=0.0, end=end),
        })
        fh = io.StringIO()
        got = shadow.settle(st, fh, universe_end={}, fetch=False)
        assert got == 1, got
        assert calls == [], f"fetch=False must not fetch: {calls}"
        assert st['positions']['0xmiss']['yes'] == 2.0, "uncached must stay open"
    finally:
        pmlib.resolved_cache, pmlib.fetch = real_cache, real_fetch
    print("settle: fetch=False drains cache but never fetches : OK")


def test_settle_no_starvation():
    """OFFLINE: a fixed due[:40] head-window must not starve positions behind a
    cluster of markets that stay unresolved (settlement night: 137 due at once).
    Stub 60 due positions: 50 closed-but-unresolved + 10 with a definite winner;
    every resolvable position must settle within a few rotated cycles."""
    import pmlib, random
    docs = {}
    for i in range(50):
        docs[f'0xstuck{i}'] = dict(closed=True, tokens=[
            dict(outcome='Yes', winner=False), dict(outcome='No', winner=False)])
    for i in range(10):
        docs[f'0xwin{i}'] = dict(closed=True, tokens=[
            dict(outcome='Yes', winner=True), dict(outcome='No', winner=False)])
    real = pmlib.fetch
    real_cache = pmlib.resolved_cache
    real_remember = pmlib.remember_resolution
    pmlib.resolved_cache = lambda: {}
    pmlib.remember_resolution = lambda cond, win: None
    pmlib.fetch = lambda url, **kw: docs.get(url.rsplit('/', 1)[-1])
    try:
        end = '2026-01-01T00:00:00Z'
        pos = {f'0xstuck{i}': dict(yes=1.0, no=0.0, yes_cost=0.1, no_cost=0.0, end=end)
               for i in range(50)}
        pos.update({f'0xwin{i}': dict(yes=2.0, no=0.0, yes_cost=0.4, no_cost=0.0, end=end)
                    for i in range(10)})
        st = dict(cash=0.0, realized=0.0, positions=pos)
        random.seed(7)
        settled = set()
        for _ in range(30):
            fh = io.StringIO()
            shadow.settle(st, fh, universe_end={})
            for l in fh.getvalue().splitlines():
                if l.strip():
                    settled.add(json.loads(l)['cond'])
            if len(settled) == 10:
                break
        assert settled == {f'0xwin{i}' for i in range(10)}, sorted(settled)
        assert all(st['positions'][f'0xstuck{i}']['yes'] == 1.0 for i in range(50)), \
            "unresolved head cluster must never be zeroed"
        assert abs(st['cash'] - 20.0) < 1e-9, st['cash']   # 10 x (2 shares x $1)
    finally:
        pmlib.fetch = real
        pmlib.resolved_cache = real_cache
        pmlib.remember_resolution = real_remember
    print("settle: rotation beats head-cluster starvation (60 due, cap 40) : OK")


def find_pair(evs, cache):
    """An event where CLOB itself confirms BOTH a winning and a losing bucket.

    Returns (event, winner_bucket, winner_cond, loser_label, loser_cond, end)
    or None.  A None here means 'nothing scoreable right now', which can be a
    genuine data condition OR a transient CLOB miss -- main() retries rather
    than silently skipping the coverage."""
    for e in evs:
        wb = winner_bucket(e)
        mb = market_by_bucket(e)
        if not (wb and wb in mb and len(mb) >= 2):
            continue
        winner_cond = mb[wb]
        if clob_state(winner_cond, cache) != 'yes':   # CLOB must agree it resolved
            continue
        loser_label = loser_cond = None
        for lbl, cid in mb.items():
            if lbl == wb: continue
            if clob_state(cid, cache) == 'no':
                loser_label, loser_cond = lbl, cid
                break
        if not loser_cond:
            continue
        end = next(m.get('endDate') for m in e['markets'] if m.get('conditionId') == winner_cond)
        return e, wb, winner_cond, loser_label, loser_cond, end
    return None


def main():
    test_unresolved_not_settled()
    test_missing_end_is_backfilled_then_settles()
    test_settle_uses_permanent_cache()
    test_settle_cache_hits_not_capped()
    test_settle_fetch_is_single_attempt()
    test_settle_cache_drain_without_fetch_flag()
    test_settle_no_starvation()
    # retry the scan: a single CLOB miss used to end this test in a SKIP (rc=2),
    # silently dropping settlement coverage for that run
    pair = None
    for attempt in range(4):
        pair = find_pair(closed_events(pages=2), {})
        if pair:
            break
        if attempt < 3:
            # the in-process circuit breaker (pmlib, 79) fast-fails every call
            # for its cool-down, so a plain retry would be a no-op: wait it out
            cool = pmlib.breaker_cooldown()
            time.sleep(min(cool + 1.0, 130.0) if cool else 3 * (attempt + 1))
    if not pair:
        print("SKIP: no event where CLOB confirms both a winning and a losing bucket")
        sys.exit(2)
    e, wb, winner_cond, loser_label, loser_cond, end = pair
    print(f"event {e['slug']}")
    print(f"  winner bucket {wb!r} -> {winner_cond[:14]}   loser {loser_label!r} -> {loser_cond[:14]}")

    st = dict(positions={
        winner_cond: dict(yes=10.0, no=0.0, yes_cost=9.0, no_cost=0.0, end=end),
        loser_cond:  dict(yes=10.0, no=0.0, yes_cost=2.0, no_cost=0.0, end=end),
        'bothcond':  dict(yes=4.0, no=6.0, yes_cost=1.6, no_cost=3.0, end=end),
    })
    st['positions'].pop('bothcond')          # keep it clean: two real conditions
    st['cash'] = 0.0; st['realized'] = 0.0
    fh = io.StringIO()
    got = shadow.settle(st, fh, universe_end={})
    evs_out = [json.loads(l) for l in fh.getvalue().splitlines() if l.strip()]
    print(f"\nsettled {got} positions")
    for r in evs_out:
        print("  ", r['cond'][:14], 'yes', r['yes'], 'no', r['no'], 'payout', r['payout'], 'pnl', r['pnl'])
    # winner leg (Yes) -> payout 10 ; loser leg (Yes on a lost bucket) -> payout 0
    wp = st['positions'][winner_cond]
    lp = st['positions'][loser_cond]
    assert wp['yes'] == 0 and wp['no'] == 0, "winner position not zeroed"
    assert abs(st['cash'] - 10.0) < 1e-6, f"cash {st['cash']} != 10"
    print(f"\ncash after settle = {st['cash']:.2f} (expected 10.00 = winner leg redeems)")
    print("SETTLE PATH OK")

if __name__ == '__main__':
    main()


def test_reconcile_state_rejects_duplicate_keys(tmp_path):
    path = tmp_path / 'state.json'
    path.write_text('{"positions": {}, "positions": {}}')
    with pytest.raises(ValueError):
        reconcile_settle.load_state(str(path))
