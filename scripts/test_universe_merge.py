#!/usr/bin/env python3
"""Regression for universe merge-floor + rebuild (no network).

Gamma's event paging can return a strict SUBSET of the live universe; accepting
it evicts live markets (recorder stops their books, held inventory goes stale,
sweeper stops their prints).  merge_universe() must therefore be a monotone
union bounded only by expiry:
  * fresh rows win on conflict, old rows survive until their endDate passes;
  * an empty fetch changes nothing;
  * rows with a past endDate are dropped on BOTH sides.
rebuild_universe.collect() must union the recent hist snapshots (window-bounded)
with the current file, so an already-clobbered universe.json can be repaired.
Run: python3 scripts/test_universe_merge.py
"""
import sys, os, json, tempfile
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from recorder import merge_universe, parse_end
import rebuild_universe as rb

NOW = parse_end('2026-10-14T14:00:00Z')
SOON = '2026-10-14T18:00:00Z'          # after NOW
PAST = '2026-10-14T06:00:00Z'          # before NOW

def row(c, end=SOON, **kw):
    d = dict(conditionId=c, yes='y' + c, no='n' + c, end=end, vol24=1.0, tick=0.001)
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
    old = [row('0x1'), row('0x2', end=PAST)]
    m = merge_universe(old, [], now=NOW)
    assert [r['conditionId'] for r in m] == ['0x1'], m
    m2 = merge_universe(old, [row('0x9', end=PAST)], now=NOW)
    assert [r['conditionId'] for r in m2] == ['0x1'], m2
    assert merge_universe([], [], now=NOW) == []
    m3 = merge_universe([row('0x1', end=PAST)], [row('0x1')], now=NOW)
    assert len(m3) == 1 and m3[0]['end'] == SOON, m3
    print("merge: empty fetch no-op; expiry drops past rows both sides: OK")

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
    test_dedup_and_stability()
    test_parse_end_is_utc()
    test_rebuild_unions_recent_snapshots()
    print("all universe-merge regressions passed")
