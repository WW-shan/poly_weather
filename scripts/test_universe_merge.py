#!/usr/bin/env python3
"""Regression for universe merge-floor + rebuild (no network).

Gamma's event paging can return a strict SUBSET of the live universe; accepting
it evicts live markets (recorder stops their books, held inventory goes stale,
sweeper stops their prints).  merge_universe() must therefore be a monotone
union bounded only by expiry:
  * fresh rows win on conflict, old rows survive until known closed;
  * acceptingOrders=True survives a past gamma endDate;
  * acceptingOrders=False is dropped immediately;
  * an empty fetch changes nothing;
  * unrefreshed rows get a 48h grace after endDate;
  * explicit closed/inactive ids from the latest scan are dropped;
  * legacy rows without a refresh timestamp cannot live forever.
rebuild_universe.collect() must union the recent hist snapshots (window-bounded)
with the current file, so an already-clobbered universe.json can be repaired.
Run: python3 scripts/test_universe_merge.py
"""
import sys, os, json, tempfile
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from recorder import merge_universe, parse_end
import recorder
import rebuild_universe as rb

NOW = parse_end('2026-10-14T14:00:00Z')
SOON = '2026-10-14T18:00:00Z'          # after NOW
PAST = '2026-10-14T06:00:00Z'          # before NOW
OLD = '2026-10-01T06:00:00Z'           # beyond the endDate grace

def row(c, end=SOON, **kw):
    d = dict(conditionId=c, yes='y' + c, no='n' + c, end=end, vol24=1.0,
             tick=0.001, seen=int(NOW))
    d.update(kw)
    return d

def test_union_survives_partial_fetch():
    old = [row('0x1'), row('0x2'), row('0x3')]
    new = [row('0x3', vol24=9.0), row('0x4')]          # paging lost 0x1 / 0x2
    m = merge_universe(old, new, now=NOW)
    assert [r['conditionId'] for r in m] == ['0x1', '0x2', '0x3', '0x4'], m
    assert m[2]['vol24'] == 9.0, "fresh row must win on conflict"
    print("merge: partial fetch -> union (fresh wins, extras appended): OK")

def test_empty_fetch_and_expiry():
    old = [row('0x1'), row('0x2', end=OLD)]
    m = merge_universe(old, [], now=NOW)
    assert [r['conditionId'] for r in m] == ['0x1'], m
    m2 = merge_universe(old, [row('0x9', end=OLD)], now=NOW)
    assert [r['conditionId'] for r in m2] == ['0x1'], m2
    assert merge_universe([], [], now=NOW) == []
    m3 = merge_universe([row('0x1', end=OLD)], [row('0x1')], now=NOW)
    assert len(m3) == 1 and m3[0]['end'] == SOON, m3
    print("merge: empty fetch no-op; old rows drop after grace: OK")


def test_accepting_orders_beats_gamma_end_date():
    old = [row('0x1', end=PAST, accepting=True)]
    m = merge_universe(old, [], now=NOW)
    assert [r['conditionId'] for r in m] == ['0x1'], m
    closed = [row('0x1', end=SOON, accepting=False)]
    assert merge_universe(closed, [], now=NOW) == []
    # A fresh row wins over an old accepting row.
    m = merge_universe([row('0x1', end=SOON, accepting=True)],
                       [row('0x1', end=SOON, accepting=False)], now=NOW)
    assert m == [], m
    print("merge: acceptingOrders=True survives past endDate: OK")


def test_unrefreshed_accepting_row_gets_short_post_end_grace():
    just_past = row('0x1', end='2026-10-14T07:00:00Z', accepting=True)
    assert merge_universe([just_past], [], now=NOW) == [just_past]
    too_old = row('0x1', end='2026-10-14T01:00:00Z', accepting=True)
    assert merge_universe([too_old], [], now=NOW) == []
    refreshed = row('0x1', end='2026-10-14T01:00:00Z', accepting=True)
    assert merge_universe([refreshed], [row('0x1', end='2026-10-14T01:00:00Z',
                                             accepting=True)], now=NOW)
    print("merge: only fresh accepting rows survive a long-past endDate: OK")


def test_unrefreshed_accepting_row_expires():
    stale = row('0x1', end=PAST, accepting=True, seen=NOW - 8 * 86400)
    assert merge_universe([stale], [], now=NOW) == []
    fresh = row('0x1', end=PAST, accepting=True, seen=NOW - 60)
    assert merge_universe([fresh], [], now=NOW) == [fresh]
    print("merge: unrefreshed accepting row expires after 7d: OK")


def test_closed_ids_and_missing_seen_are_evicted():
    stale = row('0x1', end=PAST, accepting=True)
    stale.pop('seen')
    assert merge_universe([stale], [], now=NOW) == []
    live = row('0x2', end=SOON, accepting=True)
    assert merge_universe([live], [], now=NOW, closed={'0x2'}) == []
    assert merge_universe([], [row('0x3')], now=NOW, closed={'0x3'}) == []
    print("merge: closed ids + missing-seen legacy rows evicted: OK")


def test_universe_uses_accepting_orders(monkeypatch):
    def market(cid, end, accepting, closed=False):
        return dict(active=True, closed=closed, acceptingOrders=accepting,
                    endDate=end, volume24hr=1000, conditionId=cid,
                    groupItemTitle=cid, slug='highest-temperature-' + cid,
                    clobTokenIds=json.dumps(['y' + cid, 'n' + cid]),
                    orderPriceMinTickSize=0.001)

    closed = set()
    ev = {'slug': 'weather', 'markets': [
        market('0xopen', '2000-01-01T00:00:00Z', True),
        market('0xclosed', '2999-01-01T00:00:00Z', True, closed=True),
        market('0xnoaccept', '2999-01-01T00:00:00Z', False),
    ]}
    monkeypatch.setattr(recorder, 'get_events', lambda force=False, **_kwargs: [ev])
    rows = recorder.universe(min_vol=0, force=True, closed_cids=closed)
    assert [r['conditionId'] for r in rows] == ['0xopen'], rows
    assert rows[0]['accepting'] is True
    assert closed == {'0xclosed'}, closed
    print("universe: acceptingOrders authoritative + closed ids emitted: OK")


def test_universe_rejects_nonfinite_volume_and_tick(monkeypatch):
    def market(cid, vol, tick):
        return dict(active=True, closed=False, acceptingOrders=True,
                    endDate='2999-01-01T00:00:00Z', volume24hr=vol,
                    conditionId=cid, groupItemTitle=cid, slug='highest-temperature-' + cid,
                    clobTokenIds=json.dumps(['y' + cid, 'n' + cid]),
                    orderPriceMinTickSize=tick)

    ev = {'slug': 'weather', 'markets': [
        market('0xgood', 100, 0.001),
        market('0xnanvol', float('nan'), 0.001),
        market('0xbadtick', 100, 'bad'),
        dict(market('0xnotoad', 100, 0.001), clobTokenIds='[]'),
    ]}
    no_slug = market('0xnoslug', 100, 0.001)
    no_slug.pop('slug')
    no_slug['question'] = 'highest-temperature-no-slug'
    ev['markets'].append(no_slug)
    monkeypatch.setattr(recorder, 'get_events', lambda force=False, **_kwargs: [ev])
    rows = recorder.universe(min_vol=50, force=True)
    assert [r['conditionId'] for r in rows] == ['0xgood', '0xnoslug'], rows
    assert rows[1]['slug'] == 'highest-temperature-no-slug', rows[1]
    print("universe: invalid volume/tick/tokens rejected: OK")

def test_dedup_and_stability():
    old = [row('0x1'), row('0x1', vol24=5.0), row('0x2')]   # hist may repeat rows
    m = merge_universe(old, [row('0x1')], now=NOW)
    assert [r['conditionId'] for r in m] == ['0x1', '0x2'], m
    assert m[0]['vol24'] == 1.0, m[0]                        # first occurrence kept
    print("merge: dedup by conditionId, order stable: OK")

def test_parse_end_is_utc():
    """The regression that evicted the whole 12Z cohort at 12:00 LOCAL time:
    naive strptime + .timestamp() read '12:00Z' as 12:00 CST (=04:00Z), so
    every row ending 12:00Z was dropped 8h early (11:38 snapshot 1224 rows ->
    12:02 snapshot 615 rows, all 609 12Z buckets gone while still trading)."""
    import calendar, datetime
    for s in ('2026-10-14T12:00:00Z', '2026-10-15T12:00:00Z'):
        want = calendar.timegm(datetime.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').timetuple())
        assert parse_end(s) == want, (s, parse_end(s), want)
    assert parse_end('') == 0.0 and parse_end('garbage') == 0.0
    noon_cst = parse_end('2026-10-14T04:00:00Z')            # 12:00 CST local
    row12 = row('0x1', end='2026-10-14T12:00:00Z')          # real close 20:00 CST
    assert merge_universe([row12], [], now=noon_cst) == [row12], \
        "12Z cohort must survive local noon"
    print("parse_end: UTC-exact (12Z cohort survives local noon): OK")

def test_utc_end_conversion_is_dst_safe():
    import calendar
    import datetime
    import pmlib
    import shadow
    import criterion1
    import verdict_check

    iso = '2026-10-14T12:00:00Z'
    expected = calendar.timegm(datetime.datetime.strptime(
        iso, '%Y-%m-%dT%H:%M:%SZ').timetuple())
    old_tz = os.environ.get('TZ')
    try:
        os.environ['TZ'] = 'America/Los_Angeles'
        time.tzset()
        assert parse_end(iso) == expected
        assert pmlib.utc_epoch(iso) == expected
        assert criterion1.parse_end(iso) == expected
        assert verdict_check.parse_end(iso) == expected
        assert pmlib.market_due(iso, now=expected - 1, grace=0) is False
        assert pmlib.market_due(iso, now=expected + 1, grace=0) is True
        shadow._END_EPOCH.clear()
        assert shadow.end_epoch(iso) == expected
    finally:
        if old_tz is None:
            os.environ.pop('TZ', None)
        else:
            os.environ['TZ'] = old_tz
        time.tzset()

def test_rebuild_unions_recent_snapshots():
    d = tempfile.mkdtemp(prefix='rebuild_uni_test_')
    hist = os.path.join(d, 'universe_hist.jsonl')
    uni = os.path.join(d, 'universe.json')
    with open(hist, 'w') as fh:
        fh.write(json.dumps(dict(ts=int(NOW) - 3600, rows=[row('0x1'), row('0x2')])) + '\n')
        fh.write(json.dumps(dict(ts=int(NOW) - 60, rows=[row('0x2'), row('0x3')])) + '\n')
        fh.write(json.dumps(dict(ts=int(NOW) - 30 * 3600, rows=[row('0x9')])) + '\n')  # out of window
        fh.write('{torn\n')                                    # torn line tolerated
    json.dump([row('0x3')], open(uni, 'w'))                    # clobbered: only 0x3
    merged, before, n = rb.collect(hist, uni, hours=12, now=NOW)
    assert before == 1 and n == 2, (before, n)
    assert sorted(r['conditionId'] for r in merged) == ['0x1', '0x2', '0x3'], merged
    assert not any(r['conditionId'] == '0x9' for r in merged), "old snapshot must stay out"
    print("rebuild: window-bounded union of snapshots repairs clobbered file: OK")

if __name__ == '__main__':
    test_union_survives_partial_fetch()
    test_empty_fetch_and_expiry()
    test_accepting_orders_beats_gamma_end_date()
    test_unrefreshed_accepting_row_gets_short_post_end_grace()
    test_unrefreshed_accepting_row_expires()
    test_closed_ids_and_missing_seen_are_evicted()
    mp = __import__('pytest').MonkeyPatch()
    try:
        test_universe_uses_accepting_orders(mp)
        test_universe_rejects_nonfinite_volume_and_tick(mp)
    finally:
        mp.undo()
    test_dedup_and_stability()
    test_parse_end_is_utc()
    test_rebuild_unions_recent_snapshots()
    print("all universe-merge regressions passed")
