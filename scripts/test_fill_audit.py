#!/usr/bin/env python3
"""Offline regression for fill_audit (expected-vs-booked matching).

Run: python3 scripts/test_fill_audit.py
"""
import os, sys
import json, tempfile
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_audit as fa


def main():
    iv = [dict(cond='c1', leg='yes', price=0.30, t0=100, t1=200),
          dict(cond='c1', leg='no', price=0.68, t0=100, t1=200)]
    amap = {'y1': ('c1', 'yes'), 'n1': ('c1', 'no')}
    prints = [
        dict(ts=150, asset='y1', side='SELL', price=0.29, size=1.0),   # direct fill of yes bid
        dict(ts=150, asset='y1', side='SELL', price=0.31, size=1.0),   # above bid -> no
        dict(ts=250, asset='y1', side='SELL', price=0.20, size=1.0),   # outside interval -> no
        dict(ts=150, asset='y1', side='BUY',  price=0.28, size=1.0),   # buy YES -> fills no bid if 0.68 >= 0.72? no
        dict(ts=150, asset='y1', side='BUY',  price=0.33, size=1.0),   # 1-0.33=0.67 <= 0.68 -> fill no bid
        dict(ts=150, asset='zz', side='SELL', price=0.10, size=1.0),   # unknown asset -> no
    ]
    assert fa.count_expected(iv, prints, amap) == 2, fa.count_expected(iv, prints, amap)
    print("count_expected: direct + complement rule   : OK")

    # complementary side uses the OTHER leg's interval
    iv2 = [dict(cond='c1', leg='no', price=0.50, t0=0, t1=999)]
    # BUY YES @0.51 == SELL NO @0.49 -> reaches our NO bid at 0.50
    assert fa.count_expected(
        iv2, [dict(ts=10, asset='y1', side='BUY', price=0.51, size=1.0)], amap) == 1
    assert fa.count_expected(
        iv2, [dict(ts=10, asset='y1', side='BUY', price=0.49, size=1.0)], amap) == 0
    print("count_expected: BUY-complement boundary    : OK")

    # Interval end is half-open, matching shadow.process_prints: a print at
    # t1 belongs to the replacement interval, not the one being closed.
    iv3 = [dict(cond='c1', leg='yes', price=0.30, t0=100, t1=200)]
    assert fa.count_expected(
        iv3, [dict(ts=200, asset='y1', side='SELL', price=0.29, size=1.0)], amap) == 0
    assert fa.count_expected(
        iv3, [dict(ts=199, asset='y1', side='SELL', price=0.29, size=1.0)], amap) == 1
    print("count_expected: half-open interval end     : OK")

    # A multi-level SELL sweep must first consume volume above our bid.  A
    # sweep that only prints above the quote cannot be counted as expected.
    iv5 = [dict(cond='c1', leg='yes', price=0.30, remaining=100.0,
                t0=100, t1=200)]
    assert fa.count_expected(
        iv5, [dict(ts=150, asset='y1', side='SELL', price=0.35, size=10.0)],
        amap) == 0
    assert fa.count_expected(
        iv5, [dict(ts=150, asset='y1', side='SELL', price=0.35, size=10.0),
              dict(ts=150, asset='y1', side='SELL', price=0.29, size=10.0)],
        amap) == 1
    print("count_expected: sweep level reach          : OK")

    # A print that only consumes queue ahead of us is not an expected fill.
    iv4 = [dict(cond='c1', leg='yes', price=0.30, t0=100, t1=200,
                ahead=70.0, remaining=150.0)]
    assert fa.count_expected(
        iv4, [dict(ts=150, asset='y1', side='SELL', price=0.30, size=9.78)],
        amap) == 0
    assert fa.count_expected(
        iv4, [dict(ts=150, asset='y1', side='SELL', price=0.30, size=70.0)],
        amap) == 0
    assert fa.count_expected(
        iv4, [dict(ts=150, asset='y1', side='SELL', price=0.30, size=70.01)],
        amap) == 1
    print("count_expected: FIFO ahead consumption      : OK")

    d = tempfile.mkdtemp()
    with open(os.path.join(d, 'events.jsonl'), 'w') as fh:
        fh.write(json.dumps(dict(ev='fill', ts=1000, print_ts=500)) + '\n')
        fh.write(json.dumps(dict(ev='fill', ts=1000, print_ts=950)) + '\n')
        fh.write(json.dumps(dict(ev='merge', ts=1000, print_ts=950)) + '\n')
    assert fa.booked_fills(d, 900) == 1, fa.booked_fills(d, 900)
    assert fa.booked_fills(d, 900, 960) == 1, fa.booked_fills(d, 900, 960)
    assert fa.booked_fills(d, 900, 940) == 0, fa.booked_fills(d, 900, 940)
    print("booked_fills: print_ts clock                : OK")

    # The audit window is bounded by the retained interval history, not by the
    # requested wall-clock window.  A 24h request with 2h of state must not
    # compare 24h of fills against 2h of expected prints.
    assert fa.interval_coverage(
        [dict(t0=1000, t1=2000), dict(t0=2000, t1=3000)], 0, 3100, 0) == (1000, 3100)
    assert fa.interval_coverage(
        [dict(t0=1000, t1=2000), dict(t0=2000, t1=3000)], 1500, 3100, 0) == (1500, 3100)
    assert fa.interval_coverage([], 0, 3100, 0) == (None, None)
    print("interval_coverage: state retention bound   : OK")

    # A print appended seconds before the next desk cycle is not a zero-fill
    # bug yet.  Both the trade clock and the exact ingest clock are bounded.
    assert fa.print_eligible(dict(ts=1000), 900, 1100)
    assert not fa.print_eligible(dict(ts=1200), 900, 1100)
    assert not fa.print_eligible(dict(ts=1000, ingest_ts=1200), 900, 1100)
    assert fa.print_eligible(dict(ts=1000, ingest_ts=1050), 900, 1100)
    print("print_eligible: desk lag grace              : OK")

    # an arm pinned at its cap rests no quotes: closed intervals must not be
    # reported as a fill bug.  A genuinely resting arm with zero fills still is.
    assert fa.classify(5, 0, 0.05, True) == 'FLAG: zero fills despite qualifying prints'
    assert fa.classify(5, 0, 0.05, False) == ''
    assert fa.classify(100, 1, 0.05, True).startswith('low ratio')
    assert fa.classify(0, 0, 0.05, False) == ''
    assert fa.classify(5, 0, 0.05, True, state_age=86400) == \
        'STALE_STATE: not a current fill verdict'
    assert fa.classify(5, 0, 0.05, True, state_age=30) == \
        'FLAG: zero fills despite qualifying prints'
    assert fa.classify(5, 0, 0.05, True, coverage_s=120,
                       warmup_s=900).startswith('WARMUP:')
    assert fa.classify(5, 0, 0.05, True, coverage_s=901,
                       warmup_s=900) == \
        'FLAG: zero fills despite qualifying prints'
    assert fa.audit_warmup_age(
        {'generation_started': 1000}, coverage_s=7200, state_mtime=1300) == 300
    assert fa.audit_warmup_age({}, coverage_s=7200, state_mtime=1300) == 7200
    print("classify: idle arm (no live quotes) skipped  : OK")
    print("ALL FILL_AUDIT TESTS PASSED")


if __name__ == '__main__':
    main()


def test_booked_fills_rejects_bad_jsonl(tmp_path):
    (tmp_path / 'events.jsonl').write_text('{"ev": "fill", "ev": "merge"}\n')
    with pytest.raises(ValueError):
        fa.booked_fills(str(tmp_path), 0)


def test_dedupe_prevents_gt_trades_double_count():
    # The same trade is present in both tape files.  Its two identical rows
    # must not turn 60 shares into 120 and clear a 70-share queue ahead.
    iv = [dict(cond='c1', leg='yes', price=0.30, t0=100, t1=200,
               ahead=70.0, remaining=150.0)]
    amap = {'y1': ('c1', 'yes')}
    p = dict(ts=150, cond='c1', asset='y1', side='SELL', price=0.30,
             size=60.0, wallet='w1')
    assert fa.count_expected(iv, [p, dict(p)], amap) == 0


def test_count_expected_consumes_ahead_across_prints():
    # The state stores the queue depth after all processed prints.  Replaying
    # the same final depth for every print double-counts queue consumption and
    # turns a correct zero fill into a false audit alarm.
    iv = [dict(cond='c1', leg='yes', price=0.30, t0=100, t1=200,
               ahead=10.0, remaining=250.0)]
    amap = {'y1': ('c1', 'yes')}
    prints = [
        dict(ts=150, asset='y1', side='SELL', price=0.30, size=5.25),
        dict(ts=151, asset='y1', side='SELL', price=0.30, size=5.25),
    ]
    assert fa.count_expected(iv, prints, amap) == 1


def test_live_gate_profile_is_in_expected_vs_booked_arms():
    # final_audit expects the actual b250_atcap3c profile to appear in this
    # producer's output; a missing arm must be a hard configuration failure.
    assert ('data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_'
            'lowfirst_8095') in fa.ARMS
