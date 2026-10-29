#!/usr/bin/env python3
"""Regression tests for the FIFO queue replay (FINDINGS §63).

The replay re-derives the desk's fills from the print tape under an explicit
queue model, so its numbers replace the shadow's "a print at/below our bid is
our fill" assumption.  What is pinned here:

  * REBUILD: every interval starts from its FULL size.  state.json's
    `remaining` was already decremented by the desk; starting from it double
    charges the same prints (measured coverage 37% vs 96% after the fix).
  * FIFO: a print that reaches our level eats the size resting AHEAD of us
    first; only the remainder fills us.  A quote that created a new level
    (our price > quote-time best bid) has nothing ahead of it.
  * the pair-cost cap is enforced per fill (same as shadow.process_prints),
    so a second leg is never accepted above $1 - min_edge.
  * complete pairs merge for $1 immediately (realized = m * (1 - yes_avg - no_avg)).
  * the window is closed: prints after t1 do not fill an interval.
  * seed_inventory rebuilds the desk's position at the window start from the
    event log (fills by print_ts, settles by ts) -- without it, gains from a leg
    acquired before the window are invisible.

Run: python3 scripts/test_queue_replay.py
"""
import os, sys, json, shutil, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import queue_replay as qr

TOK = {'0xC': ('YES', 'NO')}


def IV(price=0.50, size=20.0, leg='yes', t0=1000, t1=1100, q_bid=None, **kw):
    d = dict(cond='0xC', leg=leg, price=price, size=size, remaining=size,
             t0=t0, t1=t1, q_bid=q_bid, q_bid_sz=kw.pop('q_bid_sz', None),
             q_ask=kw.pop('q_ask', None))
    d.update(kw)
    return d


def PRINTS(yes=(), no=()):
    return {('0xC', 'YES'): list(yes), ('0xC', 'NO'): list(no)}


def run(ivs, prints, mode='queue', inv=None, window_events=None, t_max=None,
        t_min=None):
    groups, hits = qr.build_hits(ivs, TOK, prints)
    levels = {id(iv): (iv['q_bid'], float(iv.get('q_bid_sz') or 0.0), iv.get('q_ask'), 'quote')
              for iv in ivs}
    return qr.simulate(groups, hits, mode, levels,
                       inv if inv is not None else {},
                       window_events=window_events, t_max=t_max, t_min=t_min)


def test_rebuild_ignores_state_remaining():
    """A stale `remaining=0` must NOT suppress the replay (the desk already spent
    that budget on prints the replay re-derives itself)."""
    iv = IV(price=0.50, size=20, remaining=0.0)
    fills, *_ = run([iv], PRINTS(yes=[(1050, 'SELL', 0.50, 20)]))
    assert len(fills) == 1 and abs(fills[0]['size'] - 20) < 1e-9, fills
    print("rebuild from full size            : OK")


def test_fifo_queue_ahead():
    # we JOINED the level: 15 shares rest ahead of us -> a 10-lot print misses us
    iv = IV(price=0.50, size=20, q_bid=0.50, q_bid_sz=15.0)
    fills, _, _, _, stats = run([iv], PRINTS(yes=[(1050, 'SELL', 0.50, 10)]))
    assert fills == [] and abs(stats['ahead_eaten'] - 10) < 1e-9, (fills, stats)
    # ... and a 20-lot print fills us for exactly the remainder
    fills, _, _, _, stats = run([iv], PRINTS(yes=[(1050, 'SELL', 0.50, 20)]))
    assert len(fills) == 1 and abs(fills[0]['size'] - 5) < 1e-9, fills
    # we CREATED the level (our price is above the quote-time best bid): no queue
    iv = IV(price=0.51, size=20, q_bid=0.50, q_bid_sz=15.0)
    fills, _, _, _, stats = run([iv], PRINTS(yes=[(1050, 'SELL', 0.51, 10)]))
    assert len(fills) == 1 and abs(fills[0]['size'] - 10) < 1e-9, fills
    # optimistic mode ignores the queue entirely (that is how it validates the desk)
    iv = IV(price=0.50, size=20, q_bid=0.50, q_bid_sz=15.0)
    fills, *_ = run([iv], PRINTS(yes=[(1050, 'SELL', 0.50, 10)]), mode='optimistic')
    assert len(fills) == 1 and abs(fills[0]['size'] - 10) < 1e-9, fills
    print("FIFO ahead (join vs head)         : OK")


def test_sell_sweep_hits_highest_bid_first():
    low = IV(price=0.50, size=10, q_bid=0.50, q_bid_sz=0)
    high = IV(price=0.55, size=10, q_bid=0.55, q_bid_sz=0)
    fills, *_ = run([low, high], PRINTS(yes=[(1050, 'SELL', 0.49, 10)]))
    assert len(fills) == 1 and abs(fills[0]['price'] - 0.55) < 1e-9, fills
    print("sell sweep hits highest bid       : OK")


def test_unknown_ahead_is_flagged():
    iv = IV(price=0.50, size=20, q_bid=None, q_bid_sz=None)
    groups, hits = qr.build_hits([iv], TOK, PRINTS(yes=[(1050, 'SELL', 0.50, 5)]))
    fills, _, _, unknown, _ = qr.simulate(groups, hits, 'queue', {}, {})
    assert unknown == 1 and len(fills) == 1, (unknown, fills)
    print("unknown level -> 0 ahead, counted : OK")


def test_pair_cap_and_merge_accounting():
    """Second leg above $1 - min_edge is refused; a legal pair merges for $1."""
    yes = IV(price=0.40, size=10, leg='yes', q_bid=0.40, q_bid_sz=0)
    no = IV(price=0.65, size=10, leg='no', q_bid=0.65, q_bid_sz=0)
    # our NO bid at 0.65 is hit by the MINT channel: someone BUYs the YES leg
    # at 0.35 (1 - 0.35 = 0.65) -- prints on OUR token with side BUY would not
    # fill us and must be ignored.
    prints = PRINTS(yes=[(1050, 'BUY', 0.35, 10)], no=[(1050, 'BUY', 0.35, 10)])
    fills, merged, realized, _, _ = run([no], prints)
    assert len(fills) == 1 and abs(fills[0]['price'] - 0.65) < 1e-9, fills
    # now hold YES at 0.40 and try to mint the NO leg at 0.65 -> 1.05 > 0.99: refused
    inv = {'0xC': dict(yes=10.0, no=0.0, yes_cost=4.0, no_cost=0.0)}
    fills, merged, realized, _, _ = run([no], prints, inv=inv)
    assert fills == [] and merged == 0.0, (fills, merged)
    # at 0.58 the pair costs 0.98 -> accepted and merged immediately
    no2 = IV(price=0.58, size=10, leg='no', q_bid=0.58, q_bid_sz=0)
    inv = {'0xC': dict(yes=10.0, no=0.0, yes_cost=4.0, no_cost=0.0)}
    fills, merged, realized, _, _ = run([no2], PRINTS(yes=[(1050, 'BUY', 0.42, 10)]), inv=inv)
    assert abs(merged - 10) < 1e-9 and abs(realized - 0.2) < 1e-9, (merged, realized)
    print("pair cap + $1 merge accounting    : OK")


def test_window_is_closed():
    iv = IV(price=0.50, t0=1000, t1=1100)
    late = PRINTS(yes=[(1200, 'SELL', 0.50, 5)])
    early = PRINTS(yes=[(900, 'SELL', 0.50, 5)])
    assert run([iv], late)[0] == [] and run([iv], early)[0] == []
    assert run([iv], PRINTS(yes=[(1100, 'SELL', 0.50, 5)]))[0] == []
    # A replacement at t=1100 closes this interval and opens another one.  The
    # boundary print must fill exactly one of them, never both.
    new = IV(price=0.50, t0=1100, t1=1200)
    fills = run([iv, new], PRINTS(yes=[(1100, 'SELL', 0.50, 5)]))[0]
    assert len(fills) == 1 and fills[0]['ts'] == 1100, fills
    print("interval window [t0, t1) honoured: OK")


def test_shift_joins_counterfactual():
    """--shift-joins re-prices a JOIN one tick better (HEAD) but must never touch
    the ask: that order would be a taker and post_only would reject it."""
    join = IV(price=0.50, size=20, q_bid=0.50, q_bid_sz=15.0, q_ask=0.60)
    head = IV(price=0.51, size=20, q_bid=0.50, q_bid_sz=15.0, q_ask=0.60)
    cross = IV(price=0.50, size=20, q_bid=0.50, q_bid_sz=15.0, q_ask=0.505)
    ivs = [join, head, cross]
    levels = {id(iv): (iv['q_bid'], float(iv['q_bid_sz']), iv['q_ask'], 'quote') for iv in ivs}
    shifted, skipped, unknown = qr.shift_joins(ivs, levels, {'0xC': 0.01})
    assert (shifted, skipped, unknown) == (1, 1, 0), (shifted, skipped, unknown)
    assert abs(join['price'] - 0.51) < 1e-9, join['price']      # join -> head
    assert abs(head['price'] - 0.51) < 1e-9                      # untouched
    assert abs(cross['price'] - 0.50) < 1e-9                     # refused (would cross)
    # and the shifted quote is now a HEAD: a 5-lot print fills us entirely
    fills, *_ = run([join], PRINTS(yes=[(1050, 'SELL', 0.51, 5)]))
    assert len(fills) == 1 and abs(fills[0]['size'] - 5) < 1e-9, fills
    print("shift-joins counterfactual      : OK")


def test_coverage_matches_only_recorded():
    fills = [dict(cond='0xC', leg='yes', price=0.4, size=5, ts=1),
             dict(cond='0xC', leg='yes', price=0.4, size=5, ts=1),
             dict(cond='0xC', leg='no', price=0.6, size=5, ts=1)]
    rec = [dict(ev='fill', cond='0xC', leg='yes', price=0.4, size=5, print_ts=1)]
    v = qr.coverage(fills, rec)
    assert v['recorded'] == 1 and v['matched'] == 1 and v['replay_only'] == 2, v
    assert abs(v['coverage'] - 1.0) < 1e-9
    print("coverage counts recorded only     : OK")


def test_coverage_uses_full_economic_fill_key():
    fills = [dict(cond='0xC', leg='yes', price=0.4, size=5.0, ts=100.0)]
    rec = [dict(ev='fill', cond='0xC', leg='yes', price=0.4, size=10.0,
                print_ts=100.0)]
    v = qr.coverage(fills, rec)
    assert v['matched'] == 0 and v['missed'] == 1, v
    rec[0]['size'] = 5.0
    rec[0]['print_ts'] = 101.0
    v = qr.coverage(fills, rec)
    assert v['matched'] == 0 and v['missed'] == 1, v
    rec[0]['print_ts'] = 100.0
    v = qr.coverage(fills, rec)
    assert v['matched'] == 1 and v['missed'] == 0, v
    print("coverage uses full economic key   : OK")


def test_window_helpers_use_half_open_end_and_tape_limit():
    d = tempfile.mkdtemp(prefix='qr_window_')
    try:
        rows = [
            dict(ev='merge', ts=999, gain=99.0),
            dict(ev='merge', ts=1000, gain=1.0),
            dict(ev='settle', ts=1099, pnl=2.0),
            dict(ev='flatten', ts=1100, pnl=99.0),
        ]
        with open(os.path.join(d, 'events.jsonl'), 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        assert qr.desk_window_pnl(d, 1000, 1100) == 3.0
        rec = qr.recorded_fills(d, 1000, 1100)
        assert rec == []
    finally:
        shutil.rmtree(d)
    print("window cash helpers are bounded   : OK")


def test_window_settlement_and_flatten_update_seeded_inventory():
    iv = IV(price=0.50, size=20, t0=1000, t1=1100)
    inv = {'0xC': dict(yes=10.0, no=0.0, yes_cost=4.0, no_cost=0.0)}
    settle = dict(ev='settle', ts=1050, cond='0xC', yes=10.0, no=0.0,
                  payout=0.0, pnl=-4.0)
    fills, *_ = run([iv], PRINTS(yes=[(1060, 'SELL', 0.50, 10)]),
                    inv=inv, window_events=[settle], t_max=1100)
    assert fills == [], fills

    inv = {'0xC': dict(yes=10.0, no=0.0, yes_cost=4.0, no_cost=0.0)}
    flatten = dict(ev='flatten', ts=1050, cond='0xC', leg='yes',
                   size=10.0, price=0.3, avg=0.4, pnl=-1.0)
    fills, *_ = run([iv], PRINTS(yes=[(1060, 'SELL', 0.50, 10)]),
                    inv=inv, window_events=[flatten], t_max=1100)
    assert len(fills) == 1 and abs(fills[0]['size'] - 10.0) < 1e-9, fills
    print("window settle/flatten inventory   : OK")


def test_prewindow_inventory_event_is_not_reapplied():
    iv = IV(price=0.50, size=20, t0=1000, t1=1100)
    inv = {'0xC': dict(yes=10.0, no=0.0, yes_cost=4.0, no_cost=0.0)}
    old_settle = dict(ev='settle', ts=900, cond='0xC', yes=10.0, no=0.0,
                      payout=0.0, pnl=-4.0)
    fills, *_ = run([iv], PRINTS(yes=[(1060, 'SELL', 0.50, 10)]),
                    inv=inv, window_events=[old_settle], t_min=1000,
                    t_max=1100)
    assert len(fills) == 1 and abs(fills[0]['size'] - 10.0) < 1e-9, fills
    print("pre-window events stay in seed    : OK")


def test_load_prints_respects_tape_end():
    d = tempfile.mkdtemp(prefix='qr_prints_end_')
    real_path, real_tokens = qr.PRINTS, qr.load_tokens
    try:
        path = os.path.join(d, 'gt.jsonl')
        with open(path, 'w') as fh:
            for ts in (1000, 1050, 1100):
                fh.write(json.dumps(dict(
                    ts=ts, cond='0xC', asset='YES', price=0.5, size=5,
                    side='SELL', wallet='w1')) + '\n')
        qr.PRINTS = path
        qr.load_tokens = lambda: {'0xC': ('YES', 'NO')}
        got = qr.load_prints({'0xC'}, 1000, 1100)
        assert [x[0] for x in got[('0xC', 'YES')]] == [1000, 1050], got
    finally:
        qr.PRINTS, qr.load_tokens = real_path, real_tokens
        shutil.rmtree(d)
    print("print loader respects tape end    : OK")


def test_seed_inventory_and_desk_gain():
    d = tempfile.mkdtemp(prefix='qr_test_')
    try:
        rows = [
            # before the window: one leg + one settle that must wipe its market
            dict(ev='fill', ts=100, print_ts=100, cond='0xC', leg='yes', price=0.4, size=10),
            dict(ev='fill', ts=100, print_ts=100, cond='0xD', leg='no', price=0.5, size=7),
            dict(ev='settle', ts=200, cond='0xD', yes=0.0, no=7.0, payout=0.0, pnl=-3.5),
            # complete + flatten before the window must not leave phantom legs
            dict(ev='fill', ts=100, print_ts=100, cond='0xF', leg='yes', price=0.4, size=5),
            dict(ev='complete', ts=150, cond='0xF', leg='no', price=0.5, size=5),
            dict(ev='merge', ts=151, cond='0xF', size=5, yes_avg=0.4, no_avg=0.5, gain=0.5),
            dict(ev='fill', ts=160, print_ts=160, cond='0xG', leg='yes', price=0.4, size=5),
            dict(ev='flatten', ts=170, cond='0xG', leg='yes', price=0.3, size=5,
                 avg=0.4, pnl=-0.5),
            # inside the window: merges/pnl are the desk's own window number
            dict(ev='fill', ts=1050, print_ts=1040, cond='0xC', leg='no', price=0.55, size=10),
            dict(ev='merge', ts=1060, cond='0xC', size=10, yes_avg=0.4, no_avg=0.55, gain=0.5),
            dict(ev='settle', ts=1070, cond='0xE', yes=0.0, no=0.0, payout=1.0, pnl=0.25),
            dict(ev='flatten', ts=1080, cond='0xH', leg='yes', price=0.3, size=5,
                 avg=0.4, pnl=-0.5),
        ]
        with open(os.path.join(d, 'events.jsonl'), 'w') as fh:
            for r in rows:
                fh.write(json.dumps(r) + '\n')
        inv = qr.seed_inventory(d, 1000)
        assert set(inv) == {'0xC'}, inv                      # 0xD was settled away
        assert abs(inv['0xC']['yes'] - 10) < 1e-9 and abs(inv['0xC']['yes_cost'] - 4) < 1e-9, inv
        assert abs(qr.desk_window_pnl(d, 1000) - 0.25) < 1e-9, qr.desk_window_pnl(d, 1000)
    finally:
        shutil.rmtree(d)
    print("seed inventory / desk window pnl  : OK")


def test_seed_inventory_uses_print_time_not_booking_order():
    """A delayed pre-window fill booked after a settle must not resurrect it."""
    d = tempfile.mkdtemp(prefix='qr_seed_order_')
    try:
        rows = [
            # Economic order: fill printed at 100, settle booked at 200, fill
            # booked (late) at 300.  Sorting by booking time would apply the
            # settle first and leave phantom shares.
            dict(ev='fill', ts=300, print_ts=100, cond='0xC', leg='yes',
                 price=0.4, size=10),
            dict(ev='settle', ts=200, cond='0xC', yes=10.0, no=0.0,
                 payout=0.0, pnl=-4.0),
        ]
        with open(os.path.join(d, 'events.jsonl'), 'w') as fh:
            for r in rows:
                fh.write(json.dumps(r) + '\n')
        assert qr.seed_inventory(d, 1000) == {}
    finally:
        shutil.rmtree(d)
    print("seed inventory uses print time   : OK")


def test_seed_inventory_does_not_clear_ambiguous_settlement():
    d = tempfile.mkdtemp(prefix='qr_seed_ambiguous_')
    try:
        rows = [
            dict(ev='fill', ts=100, print_ts=100, cond='0xC', leg='yes',
                 price=0.4, size=10),
            dict(ev='settle', ts=200, cond='0xC', yes=10, no=10,
                 payout=0, pnl=-9),
        ]
        with open(os.path.join(d, 'events.jsonl'), 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        inv = qr.seed_inventory(d, 1000)
        assert abs(inv['0xC']['yes'] - 10) < 1e-9, inv
    finally:
        shutil.rmtree(d)
    print("seed inventory keeps ambiguous settle : OK")


def test_seed_inventory_falls_back_to_booking_time_without_print_ts():
    d = tempfile.mkdtemp(prefix='qr_seed_fallback_')
    try:
        with open(os.path.join(d, 'events.jsonl'), 'w') as fh:
            fh.write(json.dumps(dict(
                ev='fill', ts=1100, cond='0xC', leg='yes', price=0.4,
                size=10)) + '\n')
        assert qr.seed_inventory(d, 1000) == {}
    finally:
        shutil.rmtree(d)
    print("seed inventory falls back to booking time : OK")


def test_load_prints_uses_canonical_asset_condition():
    d = tempfile.mkdtemp(prefix='qr_asset_cond_')
    real_path, real_tokens = qr.PRINTS, qr.load_tokens
    try:
        path = os.path.join(d, 'gt.jsonl')
        with open(path, 'w') as fh:
            for cond in ('wrong', '0xC'):
                fh.write(json.dumps(dict(
                    ts=1050, cond=cond, asset='YES', price=0.5, size=5,
                    side='SELL', wallet='w1')) + '\n')
        qr.PRINTS = path
        qr.load_tokens = lambda: {'0xC': ('YES', 'NO')}
        got = qr.load_prints({'0xC'}, 1000)
        assert set(got) == {('0xC', 'YES')}, got
        assert len(got[('0xC', 'YES')]) == 2, got
    finally:
        qr.PRINTS, qr.load_tokens = real_path, real_tokens
        shutil.rmtree(d)
    print("load prints canonical asset cond : OK")


def main():
    test_rebuild_ignores_state_remaining()
    test_fifo_queue_ahead()
    test_unknown_ahead_is_flagged()
    test_pair_cap_and_merge_accounting()
    test_window_is_closed()
    test_shift_joins_counterfactual()
    test_coverage_matches_only_recorded()
    test_coverage_uses_full_economic_fill_key()
    test_window_helpers_use_half_open_end_and_tape_limit()
    test_window_settlement_and_flatten_update_seeded_inventory()
    test_prewindow_inventory_event_is_not_reapplied()
    test_load_prints_respects_tape_end()
    test_seed_inventory_and_desk_gain()
    test_seed_inventory_uses_print_time_not_booking_order()
    test_seed_inventory_does_not_clear_ambiguous_settlement()
    test_seed_inventory_falls_back_to_booking_time_without_print_ts()
    test_load_prints_uses_canonical_asset_condition()
    print("\nALL QUEUE-REPLAY TESTS PASSED")


if __name__ == '__main__':
    main()
