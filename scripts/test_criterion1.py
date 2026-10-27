#!/usr/bin/env python3
"""Regression tests for criterion1.py (64.3 criterion 1, batch form).

Pins the pooling rules that decide the model-vs-market verdict:
  * the two arms carry the same predictions -> one unit per (instant, cond);
  * the same condition frozen at two instants is TWO units (different info set);
  * post-close freezes and unresolved conditions are excluded;
  * the t-stat is the paired one over units.

Run: python3 scripts/test_criterion1.py
"""
import os, sys, json, io, math, tempfile, shutil, contextlib
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import criterion1 as c1

COHORT = '2026-10-15T12:00:00Z'


def write(d, name, ts, rows):
    json.dump(dict(ts=ts, rows=rows), open(os.path.join(d, name), 'w'))


def row(cond, p, mid, end=COHORT):
    return dict(cond=cond, end=end, p_yes=p, mid=mid, yes=1.0, no=0.0, cost=0.5,
                model_expected=p, market_expected=mid)


def main():
    d = tempfile.mkdtemp(prefix='criterion1_test_')
    real_winner, real_due = c1.resolved_winner, c1.market_due
    try:
        end_ts = c1.parse_end(COHORT)
        t1, t2 = end_ts - 28 * 3600, end_ts - 27 * 3600
        # instant 1: two arms, same predictions (dedupe), plus an unresolved cond
        write(d, 'prereg_2026-10-14_arm1.json', t1, [
            row('0xX', 0.30, 0.42), row('0xY', 0.90, 0.20), row('0xU', 0.5, 0.5)])
        write(d, 'prereg_2026-10-14_arm2.json', t1, [
            row('0xX', 0.30, 0.42), row('0xY', 0.90, 0.20)])
        # instant 2: same condition X again = a separate unit
        write(d, 'prereg_2026-10-14_t1630_arm1.json', t2, [row('0xX', 0.30, 0.42)])
        # post-close freeze must be excluded entirely
        write(d, 'prereg_2026-10-15_late.json', end_ts + 3600, [row('0xZ', 0.1, 0.1)])

        c1.resolved_winner = lambda cond, mem=None: (
            {'yes': True, 'no': False} if cond in ('0xX', '0xY', '0xZ') else None)
        c1.market_due = lambda end, now=None, **kw: True
        units, notes = c1.collect(COHORT, prereg_dir=d)
        conds = sorted(u['cond'] for u in units)
        assert conds == ['0xX', '0xX', '0xY'], conds          # deduped, not ['0xX','0xX','0xX','0xY']
        assert notes == [], notes                              # arms agree
        s1 = c1.stats([u for u in units if u['rep'] == t1])
        assert s1['n'] == 2, s1
        assert abs(s1['model'] - 0.25) < 1e-9, s1             # (0.49+0.01)/2
        assert abs(s1['market'] - 0.4882) < 1e-9, s1          # (0.3364+0.64)/2
        assert abs(s1['diff'] + 0.2382) < 1e-9, s1
        assert abs(s1['t'] + 0.6083) < 5e-3, s1
        assert c1.verdict_text(s1).startswith('MODEL better'), c1.verdict_text(s1)
        s2 = c1.stats([u for u in units if u['rep'] == t2])
        assert s2['n'] == 1 and s2['t'] is None and s2['diff'] > 0, s2
        assert 'MARKET better' in c1.verdict_text(s2), c1.verdict_text(s2)
        pooled = c1.stats(units)
        assert pooled['n'] == 3, pooled
        assert abs(pooled['diff'] + 0.10760) < 1e-9, pooled    # (0.1536-0.63+0.1536)/3
        assert pooled['t'] is not None and pooled['t'] < 0, pooled
        print("pooling rules (dedupe/instants/exclusions): OK")

        # the two desks freeze seconds apart: same instant, not two units --
        # including a gap that straddles a fixed-bucket boundary (real case)
        write(d, 'prereg_2026-10-14_arm2.json', t1 + 2, [row('0xX', 0.30, 0.42)])
        units_s, notes_s = c1.collect(COHORT, prereg_dir=d)
        assert len(units_s) == 3, [u['cond'] for u in units_s]
        assert notes_s == [], notes_s
        write(d, 'prereg_2026-10-14_arm2.json',
              t1 - (t1 % 300) + 300 - 1, [row('0xX', 0.30, 0.42)])   # 1s before a bucket edge
        write(d, 'prereg_2026-10-14_arm1.json', t1 - (t1 % 300) + 301,
              [row('0xX', 0.30, 0.42), row('0xY', 0.90, 0.20)])
        units_e, notes_e = c1.collect(COHORT, prereg_dir=d)
        assert len(units_e) == 3 and notes_e == [], ([u['cond'] for u in units_e], notes_e)
        print("second-apart arm freezes collapsed : OK")
        write(d, 'prereg_2026-10-14_arm1.json', t1,
              [row('0xX', 0.30, 0.42), row('0xY', 0.90, 0.20), row('0xU', 0.5, 0.5)])
        write(d, 'prereg_2026-10-14_arm2.json', t1,
              [row('0xX', 0.30, 0.42), row('0xY', 0.90, 0.20)])

        # arms disagreeing on a shared condition -> a NOTE, still one unit
        write(d, 'prereg_2026-10-14_arm2.json', t1, [
            row('0xX', 0.40, 0.42), row('0xY', 0.90, 0.20)])
        units2, notes2 = c1.collect(COHORT, prereg_dir=d)
        assert len(units2) == 3, units2
        assert len(notes2) == 1 and '0xX' in notes2[0], notes2
        print("arm disagreement surfaced as note : OK")

        # main() prints the per-instant + pooled block
        buf = io.StringIO()
        argv, sys.argv = sys.argv, ['criterion1.py', '--cohort', COHORT,
                                    '--prereg-dir', d]
        try:
            with contextlib.redirect_stdout(buf):
                rc = c1.main()
        finally:
            sys.argv = argv
        out = buf.getvalue()
        assert rc == 0 and 'pooled  n=  3' in out and 'lead 28.0h' in out, out
        assert 'model 0.3300' in out, out
        print("printed block                    : OK")
    finally:
        c1.resolved_winner, c1.market_due = real_winner, real_due
        shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    main()


def test_select_files_rejects_corrupt_registration(tmp_path):
    path = tmp_path / 'prereg_bad.json'
    path.write_text('{"ts": 1, "rows": [], "rows": []}')
    with pytest.raises(ValueError):
        c1.select_files(COHORT, prereg_dir=str(tmp_path))
