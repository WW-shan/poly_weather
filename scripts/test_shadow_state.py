#!/usr/bin/env python3
"""Regression for shadow-state robustness fixes (no network).

Locks two failure modes that would otherwise crash or silently freeze the desk:
  1. load_universe(): universe.json is rewritten by recorder/sweeper while the
     shadow desk reads it every cycle -> a torn/partial file must retry, then
     fall back to the last good copy; a cold start on a corrupt file must SKIP
     the cycle rather than crash (a crash-restart loop duplicated fill events
     on 2026-10-14 13:35; see FINDINGS.md "events WAL").
  2. freeze_ends(): recorder.universe() drops a market at its endDate, so a
     position that never recorded 'end' could never be redeemed by settle().
Run: python3 scripts/test_shadow_state.py
"""
import sys, os, json, tempfile, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shadow
from pmlib import atomic_write_json

GOOD = [dict(conditionId='0xaaa', yes='t1', no='t2', vol24=1.0, tick=0.001,
             end='2026-10-15T12:00:00Z')]


def _with_tmp_universe():
    """chdir into a scratch tree so load_universe()'s relative path is isolated."""
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, 'data', 'tape'))
    return d


def test_load_universe_fallback():
    real = os.getcwd()
    d = _with_tmp_universe()
    try:
        os.chdir(d)
        shadow._UNI_LAST['uni'] = None
        atomic_write_json('data/tape/universe.json', GOOD)
        uni, tok, vol, tick = shadow.load_universe()
        assert len(uni) == 1 and tok['0xaaa'] == ('t1', 't2'), (uni, tok)
        open('data/tape/universe.json', 'w').write('{torn')     # simulate a torn write
        uni2, *_ = shadow.load_universe()                       # must fall back, not raise
        assert uni2 == uni, "fallback did not return the last good copy"
        # cold start on a corrupt file must SKIP the cycle, not crash the desk
        shadow._UNI_LAST['uni'] = None
        uni3, tok3, vol3, tick3 = shadow.load_universe()
        assert uni3 == [] and tok3 == {} and vol3 == {} and tick3 == {}, (uni3, tok3)
        assert shadow._UNI_LAST['uni'] is None, "corrupt data must not be cached"
        atomic_write_json('data/tape/universe.json', {'not': 'a list'})
        uni4, tok4, vol4, tick4 = shadow.load_universe()
        assert uni4 == [] and tok4 == {} and vol4 == {} and tick4 == {}, (uni4, tok4)
        atomic_write_json('data/tape/universe.json', [
            GOOD[0], {'conditionId': '0xbad'}, 'not-a-row'])
        uni5, tok5, vol5, tick5 = shadow.load_universe()
        assert len(uni5) == 1 and tok5['0xaaa'] == ('t1', 't2'), (uni5, tok5)
        assert tok5['_end'] == {'0xaaa': '2026-10-15T12:00:00Z'}, tok5
        assert vol5 == {'0xaaa': 1.0} and tick5 == {'0xaaa': 0.001}, (vol5, tick5)
    finally:
        os.chdir(real)
        shadow._UNI_LAST['uni'] = None
    print("load_universe: torn write -> last good copy; cold-corrupt skips cycle : OK")


def test_load_pyes_skips_bad_rows():
    d = tempfile.mkdtemp()
    real = shadow.WDIR_
    try:
        shadow.WDIR_ = d
        with open(os.path.join(d, 'probs_1.json'), 'w') as fh:
            json.dump({'rows': [
                dict(cond='c1', p_yes=0.25),
                dict(cond='c2', p_yes='bad'),
                dict(p_yes=0.5),
                'not-a-row',
            ]}, fh)
        pys, raw = shadow.load_pyes()
        assert pys == {'c1': 0.25}, (pys, raw)
        with open(os.path.join(d, 'probs_2.json'), 'w') as fh:
            json.dump(['not', 'an', 'object'], fh)
        pys2, raw2 = shadow.load_pyes()
        assert pys2 == {'c1': 0.25}, (pys2, raw2)
    finally:
        shadow.WDIR_ = real
    print("load_pyes: bad rows skipped, older valid snapshot used : OK")


def test_freeze_ends():
    st = dict(positions={
        '0xaaa': dict(yes=5.0, no=0.0, yes_cost=1.0, no_cost=0.0),          # no end yet
        '0xbbb': dict(yes=1.0, no=0.0, yes_cost=0.2, no_cost=0.0, end='E1'),  # frozen
        '0xccc': dict(yes=2.0, no=0.0, yes_cost=0.4, no_cost=0.0),          # unknown market
    })
    end_map = {'0xaaa': 'E_A', '0xbbb': 'E_NEW'}
    n = shadow.freeze_ends(st, end_map)
    assert n == 1, n
    assert st['positions']['0xaaa']['end'] == 'E_A'
    assert st['positions']['0xbbb']['end'] == 'E1'      # never overwritten
    assert 'end' not in st['positions']['0xccc']        # unknown stays unknown
    assert shadow.freeze_ends(st, end_map) == 0         # idempotent
    # and settle() must now be able to see a due date for 0xaaa
    print("freeze_ends: backfills missing, never overwrites, idempotent : OK")


def test_highest_only_filter():
    uni = [
        dict(conditionId='0xh', slug='highest-temperature-in-tokyo-on-october-19-2026-21c'),
        dict(conditionId='0xl', slug='lowest-temperature-in-tokyo-on-october-19-2026-5c'),
    ]
    tok = {'0xh': ('hy', 'hn'), '0xl': ('ly', 'ln'),
           '_end': {'0xh': 'E_H', '0xl': 'E_L'}}
    vol = {'0xh': 100, '0xl': 200}
    tick = {'0xh': 0.01, '0xl': 0.001}
    t2, v2, k2 = shadow.highest_only_filter(uni, tok, vol, tick)
    assert set(t2) == {'0xh', '_end'}, t2
    assert t2['_end'] == {'0xh': 'E_H', '0xl': 'E_L'}   # metadata preserved
    assert v2 == {'0xh': 100} and k2 == {'0xh': 0.01}, (v2, k2)
    print("highest-temp-only filter                  : OK")


def test_end_map_persisted_and_history_backfill():
    # _end is state, not scratch: it must survive a restart.  Before this,
    # save_state() dropped every '_'-prefixed key, so a position whose market
    # had already left the universe could never be settled.
    d = tempfile.mkdtemp()
    real = shadow.SHADOW
    shadow.SHADOW = d
    try:
        st = shadow.load_state()
        st['_end'] = {'0xaaa': 'E_A'}
        shadow.save_state(st)
        assert shadow.load_state()['_end'] == {'0xaaa': 'E_A'}, \
            'end map was dropped by save_state'
    finally:
        shadow.SHADOW = real
    assert shadow.merge_ends({'a': '1'}, {'b': '2'}) == {'a': '1', 'b': '2'}
    assert shadow.merge_ends({'a': '1'}, {'a': '2'}) == {'a': '2'}

    # Legacy state: the market is gone from universe.json but still present in
    # the append-only tape history.  Only the requested ids are kept.
    realcwd = os.getcwd()
    d2 = tempfile.mkdtemp()
    try:
        os.chdir(d2)
        os.makedirs('data/tape')
        with open('data/tape/universe_hist.jsonl', 'w') as fh:
            fh.write(json.dumps(dict(rows=[dict(conditionId='0xaaa', end='E_A')])) + '\n')
            fh.write('{torn\n')
            fh.write(json.dumps(dict(rows=[dict(conditionId='0xbbb', end='E_B')])) + '\n')
        got = shadow.historical_ends(['0xaaa', '0xzzz'])
        assert got == {'0xaaa': 'E_A'}, got
        assert shadow.historical_ends([]) == {}
    finally:
        os.chdir(realcwd)
    print("end map persists; history backfills missing ids   : OK")


def test_load_state_backfills_legacy_defaults():
    d = tempfile.mkdtemp()
    real = shadow.SHADOW
    shadow.SHADOW = d
    try:
        atomic_write_json(os.path.join(d, 'state.json'), {'cash': 1.0})
        st = shadow.load_state()
        for key in ('positions', 'intervals', 'recent_keys',
                    'processed_prints', 'offsets', 'fills_count', 'cycle'):
            assert key in st, (key, st)
        assert st['cash'] == 1.0
        assert st['positions'] == {} and st['intervals'] == []
    finally:
        shadow.SHADOW = real
    print("legacy state defaults backfilled             : OK")


def test_load_state_backfills_missing_offsets_to_eof():
    """A newly added tape file must not replay from byte 0 after restart."""
    d = tempfile.mkdtemp()
    real = shadow.SHADOW
    realcwd = os.getcwd()
    real_books, real_prints = shadow.BOOKS_FILE, shadow.PRINTS_FILES
    try:
        os.chdir(d)
        os.makedirs('data/tape')
        for name in ('books.jsonl', 'gt.jsonl', 'trades.jsonl'):
            with open('data/tape/' + name, 'w') as fh:
                fh.write('{"old": true}\n')
        shadow.SHADOW = d
        shadow.BOOKS_FILE = 'data/tape/books.jsonl'
        shadow.PRINTS_FILES = ['data/tape/gt.jsonl', 'data/tape/trades.jsonl']
        atomic_write_json(os.path.join(d, 'state.json'), {
            'offsets': {'books.jsonl': 0, 'gt.jsonl': -3}})
        st = shadow.load_state()
        sizes = {os.path.basename(p): os.path.getsize(p)
                 for p in [shadow.BOOKS_FILE] + shadow.PRINTS_FILES}
        assert st['offsets']['books.jsonl'] == 0, st['offsets']
        assert st['offsets']['gt.jsonl'] == sizes['gt.jsonl'], st['offsets']
        assert st['offsets']['trades.jsonl'] == sizes['trades.jsonl'], st['offsets']
    finally:
        os.chdir(realcwd)
        shadow.SHADOW = real
        shadow.BOOKS_FILE, shadow.PRINTS_FILES = real_books, real_prints
    print("missing/invalid tape offsets start at EOF      : OK")


def test_load_state_corruption_fails_closed():
    """A corrupt paper ledger must never be silently replaced by an empty one."""
    d = tempfile.mkdtemp()
    real = shadow.SHADOW
    shadow.SHADOW = d
    p = os.path.join(d, 'state.json')
    try:
        with open(p, 'w') as fh:
            fh.write('{torn')
        for _ in range(2):
            try:
                shadow.load_state()
            except SystemExit as e:
                assert e.code == 2, e.code
            else:
                raise AssertionError('corrupt paper state was accepted')
        assert os.path.exists(p), 'strict load must preserve the original'
        copies = glob.glob(p + '.corrupt-*')
        assert len(copies) == 1, copies

        st = shadow.load_state(strict=False)
        assert st['positions'] == {} and st['cash'] == 0.0, st
        assert not os.path.exists(p), 'non-strict load must quarantine'
        assert len(glob.glob(p + '.corrupt-*')) == 1

        atomic_write_json(p, [])
        try:
            shadow.load_state()
        except SystemExit as e:
            assert e.code == 2, e.code
        else:
            raise AssertionError('non-object paper state was accepted')

        for bad in (
                {'cash': 0, 'positions': [], 'intervals': [], 'offsets': {},
                 'processed_prints': [], 'recent_keys': []},
                {'cash': 0, 'positions': {'c': {'yes': 1, 'no': 0,
                                                'yes_cost': 0.5, 'no_cost': 0}},
                 'intervals': [{'cond': 'c', 'leg': 'yes', 'price': 0.5,
                                'size': 1, 'remaining': 1}],
                 'offsets': {}, 'processed_prints': [], 'recent_keys': []},
                {'cash': float('nan'), 'positions': {}, 'intervals': [],
                 'offsets': {}, 'processed_prints': [], 'recent_keys': []}):
            atomic_write_json(p, bad)
            try:
                shadow.load_state()
            except SystemExit as e:
                assert e.code == 2, e.code
            else:
                raise AssertionError(f'invalid state accepted: {bad}')
    finally:
        shadow.SHADOW = real
    print("corrupt paper state: preserved, strict refusal, no reset : OK")


def test_atomic_write():
    d = tempfile.mkdtemp()
    p = os.path.join(d, 'x.json')
    atomic_write_json(p, {'a': 1})
    assert json.load(open(p)) == {'a': 1}
    atomic_write_json(p, {'b': 2})
    assert json.load(open(p)) == {'b': 2}
    assert not [f for f in os.listdir(d) if f.endswith('.tmp')], "leftover tmp file"
    print("atomic_write_json: replace works, no leftover tmp : OK")


def test_state_dir_lock_is_exclusive():
    d = tempfile.mkdtemp()
    p = os.path.join(d, 'state.lock')
    first = shadow.acquire_state_lock(p)
    assert first is not None
    assert shadow.acquire_state_lock(p) is None
    first.close()
    shadow._STATE_LOCK = None
    second = shadow.acquire_state_lock(p)
    assert second is not None
    second.close()
    shadow._STATE_LOCK = None
    print("state-dir lock is exclusive             : OK")


def test_stale_intervals_expire_after_gap():
    """A process gap must not leave old quotes live for the whole downtime."""
    st = dict(last_cycle_ts=1000.0, intervals=[
        dict(cond='c', leg='no', price=0.8, size=10, t0=1000, t1=None),
        dict(cond='d', leg='no', price=0.8, size=10, t0=1000, t1=1100),
    ])
    assert shadow.expire_stale_intervals(st, now=1100, cycle=90) == 1
    assert st['intervals'][0]['t1'] == 1090
    assert st['intervals'][1]['t1'] == 1100
    assert st['gap_seconds'] == 100
    # A short restart must also close, at the restart instant.
    st2 = dict(last_cycle_ts=1000.0, intervals=[
        dict(cond='c', leg='no', price=0.8, size=10, t0=1000, t1=None)])
    assert shadow.expire_stale_intervals(st2, now=1050, cycle=90) == 1
    assert st2['intervals'][0]['t1'] == 1050
    assert shadow.close_open_intervals(st2, now=1060) == 0
    print("stale intervals expire after gap : OK")


def test_tail_jsonl_never_replays_a_truncated_tape():
    d = tempfile.mkdtemp()
    try:
        p = os.path.join(d, 'tape.jsonl')
        with open(p, 'w') as fh:
            fh.write('{"ts":1}\n')
        rows, off = shadow.tail_jsonl(p, 10_000)
        assert rows == [] and off == os.path.getsize(p), (rows, off)
    finally:
        import shutil
        shutil.rmtree(d)
    print("truncated tape resumes at end    : OK")


def test_load_prewarm_hist_sanitizes_and_expires():
    d = tempfile.mkdtemp()
    p = os.path.join(d, 'prewarm.json')
    now = 1_000_000.0
    try:
        atomic_write_json(p, dict(built_at=now - 3600, hist={
            'c1': [[int(now - 7200), 0.5], [int(now - 3600), 0.6],
                   ['bad', 0.5], [int(now - 1000), 1.2]],
            'bad': 'not-a-list',
            5: [[int(now - 1000), 0.4]],
        }))
        assert shadow.load_prewarm_hist(p, now=now) == {
            'c1': [[int(now - 7200), 0.5], [int(now - 3600), 0.6]],
            '5': [[int(now - 1000), 0.4]]}

        atomic_write_json(p, dict(
            built_at=now - shadow.PREWARM_MAX_AGE - 1,
            hist={'c1': [[int(now - 3600), 0.5]]}))
        assert shadow.load_prewarm_hist(p, now=now) == {}

        atomic_write_json(p, dict(built_at=now - 3600, hist=[]))
        assert shadow.load_prewarm_hist(p, now=now) == {}
    finally:
        import shutil
        shutil.rmtree(d)
    print("prewarm mid history: sanitize + expire : OK")


def main():
    test_load_universe_fallback()
    test_load_pyes_skips_bad_rows()
    test_freeze_ends()
    test_highest_only_filter()
    test_end_map_persisted_and_history_backfill()
    test_load_state_backfills_legacy_defaults()
    test_load_state_backfills_missing_offsets_to_eof()
    test_load_state_corruption_fails_closed()
    test_atomic_write()
    test_state_dir_lock_is_exclusive()
    test_stale_intervals_expire_after_gap()
    test_tail_jsonl_never_replays_a_truncated_tape()
    test_load_prewarm_hist_sanitizes_and_expires()
    print("\nALL SHADOW-STATE TESTS PASSED")


if __name__ == '__main__':
    main()
