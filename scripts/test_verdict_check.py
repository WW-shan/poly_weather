#!/usr/bin/env python3
"""Regression tests for verdict_check.py (PLAN's 4g acceptance checklist).

A synthetic report carries every anchor the real post_settle chain emits; each
mutation then breaks exactly one acceptance node, so a silent regression in the
checker (or a renamed anchor in a producer) is caught here.

Run: python3 scripts/test_verdict_check.py
"""
import os, sys, json, tempfile, shutil
import calendar, datetime, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verdict_check as vc

COHORT = '2026-10-15T12:00:00Z'


def test_marker_rejects_duplicate_json_keys(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    data = tmp_path / 'data'
    data.mkdir()
    report = data / 'post_settle_2026-10-15.txt'
    report.write_text('POST-SETTLEMENT VERDICT\nend of report\n')
    (data / 'post_settle_2026-10-15.done').write_text('now\n')
    (data / 'post_settle_2026-10-15.done.json').write_text(
        '{"cohort": "' + COHORT + '", "cohort": "' + COHORT + '", '
        '"n_open": 1, "n_resolved": 1, "report": "data/post_settle_2026-10-15.txt"}')
    ok, detail = vc.check_marker(COHORT, 'data/post_settle_2026-10-15.txt')
    assert not ok and 'unreadable' in detail, detail


def test_parse_end_is_independent_of_dst_timezone():
    iso = '2026-10-14T12:00:00Z'
    expected = calendar.timegm(datetime.datetime.strptime(
        iso, '%Y-%m-%dT%H:%M:%SZ').timetuple())
    old_tz = os.environ.get('TZ')
    try:
        os.environ['TZ'] = 'America/Los_Angeles'
        time.tzset()
        assert vc.parse_end(iso) == expected
    finally:
        if old_tz is None:
            os.environ.pop('TZ', None)
        else:
            os.environ['TZ'] = old_tz
        time.tzset()


def test_prereg_sections_must_be_manifest_members(tmp_path):
    manifest = tmp_path / 'SHA256SUMS.txt'
    manifest.write_text('0' * 64 + '  data/prereg/registered.json\n')
    secs = vc.sections(
        '$ python3 scripts/preregister_settle.py --verify data/prereg/forged.json\n'
        'pre-registration data/prereg/forged.json\n')
    assert vc.unregistered_prereg_sections(
        secs, manifest=str(manifest)) == ['data/prereg/forged.json']

GOOD = """POST-SETTLEMENT VERDICT  cohort end 2026-10-15T12:00:00Z
generated 2026-10-16 12:31:00
================================================================

$ python3 scripts/ledger_audit.py --json data/ledger_audit.json
=== data/shadow: events since 10-15 10:49:13 (state cycle 1000, ev_size 1)
    real mismatches: 0   stale-replay conds: 0   rounding-only: 99   dup fill groups: 47
    dup x2 print_ts=1792010158 0x9ea1ebb43d yes px=0.061 sz=1 written ['04:37:52']
=== data/shadow_vg: events since 10-15 11:01:55 (state cycle 990, ev_size 1)
    real mismatches: 0   stale-replay conds: 0   rounding-only: 105   dup fill groups: 46
ledger audit: OK

$ python3 scripts/reconcile_settle.py --state data/shadow/state.json
state: data/shadow/state.json   cycle 1000   cash -1369.81 realized 330.52   eq_wx 700.0
closed positions: 25   cost $236.89 -> pay $241.60  settlement pnl +4.71

$ python3 scripts/reconcile_settle.py --state data/shadow_vg/state.json
state: data/shadow_vg/state.json   cycle 990   cash -1563.59 realized 260.66   eq_wx 900.0
closed positions: 25   cost $236.89 -> pay $241.60  settlement pnl +4.71

$ python3 scripts/preregister_settle.py --verify data/prereg/prereg_2026-10-14_data_shadow.json
pre-registration data/prereg/prereg_2026-10-14_data_shadow.json
  frozen 2026-10-14 15:34:49  state sha1 dba38cab3c66  cycle 188
  resolved 93/186 positions (186 conditions)
  end 2026-10-15T12:00:00Z   n  93  cost $ 780.12  model $ 760.44  market $ 705.10  ACTUAL $ 763.06   (pnl   -17.06)
  Brier on our positions' conditions: 0.1367  (n=93)
  paired Brier (same resolved rows): model 0.1367 vs market 0.1180  n=93  diff(model-market) +0.0187  t=+2.10  -> MARKET BETTER

$ python3 scripts/preregister_settle.py --verify data/prereg/prereg_2026-10-14_data_shadow_vg.json
pre-registration data/prereg/prereg_2026-10-14_data_shadow_vg.json
  frozen 2026-10-14 15:34:49  state sha1 a25db5eaf0bb  cycle 180
  resolved 106/194 positions (194 conditions)
  end 2026-10-15T12:00:00Z   n 106  cost $ 690.64  model $ 680.10  market $ 638.23  ACTUAL $ 691.72   (pnl  +11.08)
  Brier on our positions' conditions: 0.1180  (n=106)
  paired Brier (same resolved rows): model 0.1180 vs market 0.1043  n=106  diff(model-market) +0.0137  t=+1.80  -> MARKET better but insignificant (|t|<2)

$ python3 scripts/preregister_settle.py --verify data/prereg/prereg_2026-10-15_data_shadow.json
pre-registration data/prereg/prereg_2026-10-15_data_shadow.json
  frozen 2026-10-15 22:12:35  state sha1 11aa22bb33cc  cycle 1021
  post-close rows excluded: 157 (cohort had already ended when this file was frozen)

$ python3 scripts/preregister_settle.py --verify data/prereg/prereg_2026-10-15_data_shadow_vg.json
pre-registration data/prereg/prereg_2026-10-15_data_shadow_vg.json
  frozen 2026-10-15 22:12:38  state sha1 44dd55ee66ff  cycle 1009
  post-close rows excluded: 170 (cohort had already ended when this file was frozen)

$ python3 scripts/criterion1.py --cohort 2026-10-15T12:00:00Z
criterion 1: frozen model vs market, paired  cohort 2026-10-15T12:00:00Z
  pre-close registration file(s): 4
  freeze 10-14 15:34 (lead 28.4h)  n= 93  model 0.1367  market 0.1180  diff(model-market) +0.0187  t=+2.10  -> MARKET BETTER
  freeze 10-14 16:24 (lead 27.6h)  n= 99  model 0.1180  market 0.1043  diff(model-market) +0.0137  t=+1.80  -> MARKET better but insignificant (|t|<2)
  pooled  n= 192  model 0.1271  market 0.1109  diff(model-market) +0.0162  t=+2.76  -> MARKET BETTER

$ python3 scripts/cohort_mark.py --end 2026-10-15T12:00:00Z
data/shadow      marked 168/186 settled -> mark 0.5000 (was 0.4210)
data/shadow_vg   marked 180/186 settled -> mark 0.5000 (was 0.4210)

$ python3 scripts/cohort_mark.py --end 2026-10-15T12:00:00Z
data/shadow      marked 168/186 settled -> mark 0.5000 (was 0.4210)
data/shadow_vg   marked 180/186 settled -> mark 0.5000 (was 0.4210)

$ python3 scripts/adjudicate.py --equity-live
================================================================
ADJUDICATION  2026-10-16 12:30:00
================================================================

### data/shadow
  cycles 1000  fills 1900  mint 84%
  merges 420  sets 3700.5  merge gain $+260.10  (avg/set 6.93%)
  NEWLY settled positions 24: cost $170.97 -> pay $148.85  pnl $-22.12
  ---> REALIZED TOTAL (merges+settled) $+295.40   vs eq_wx $+700.00 (CIRCULAR, ignore for A/B)
  capital: avg inventory $2518  realized/avg-inv +11.96%  turnover 2.90x  holding 11.6h
  queue replay (2h): shadow model $+0.00 / FIFO $+0.00   fills 0/1

### data/shadow_vg
  cycles 990  fills 1700  mint 84%
  merges 330  sets 2900.2  merge gain $+210.76  (avg/set 7.24%)
  NEWLY settled positions 27: cost $240.89 -> pay $241.60  pnl $+0.71
  ---> REALIZED TOTAL (merges+settled) $+250.37   vs eq_wx $+900.00 (CIRCULAR, ignore for A/B)
  capital: avg inventory $1688  realized/avg-inv +14.14%  turnover 3.03x  holding 10.8h
  queue replay (2h): shadow model $+0.00 / FIFO $+0.00   fills 1/2

--- verdict (realized+settled, NOT eq_wx) ---
  data/shadow          realized $+295.40   merge $+260.10  settled $-22.12  (24 settled)  FIFO(2h) $+0.00/shadow $+0.00
  data/shadow_vg       realized $+250.37   merge $+210.76  settled $+0.71  (27 settled)  FIFO(2h) $+0.00/shadow $+0.00
  capital view (overlap window, from 10-15 11:04): +11.96% vs +14.14%  -> VALUE GATE WINS ON CAPITAL
  market marks (equity_curve, §67):
    data/shadow          mid $  +72.11  flat $+1222.37  hist $ +606.93  book $  +60.51   stale 100%
    data/shadow_vg       mid $  -48.88  flat $+1175.08  hist $ +510.95  book $  -93.28   stale 100%
  value-gate minus symmetric: $-45.03  -> SYMMETRIC WINS

$ python3 scripts/gate_scorecard.py --days 14
resolved buckets: 5731   winners: 521   markets: 521  (last 14 days)
Brier 0.0624   (uniform-prior baseline 0.0826)   lower is better

 min_p  dead_n  dead_won  locked_n  locked_lost  contested
  0.02    3103         4         1            0       2627
  0.05    3526        15         2            0       2203

         bin      n   mean_p  win_rate
 0.00-0.01    2834    0.001     0.001

catastrophic cases (dead bucket that WON / locked bucket that LOST):
  p=0.001 DEAD-but-WON   amsterdam      9°C
  p=0.018 DEAD-but-WON   seoul          28°C

$ python3 scripts/equity_curve.py --grid 300 --clob --clob-history --csv data/equity_curve.csv
=== data/shadow
  window 10-15 11:01 -> 10-16 12:00  (24.98h, 1024 samples)
  equity mid    +136.88   bid   +100.00   (start +0.00, peak +151.53, min -214.58)
  equity flat (stale parts at 0.50, arm convention)  +1203.71
  equity CLOB-book   +60.51 (bid    +6.54)  [live order books t=12:00; 176 conds]
  equity hist       +606.93  (CLOB last-trade history; start +0.00, peak +606.95, covers 100%)
  STALE marks: $1200.44 of $1300.61 inventory (92%), 180/216 conds, worst age 30.2h
  hourly equity (mid | hist):
    10-15 12:00  mid    -26.53   hist   -24.32   inv   710.68   stale   1%

=== data/shadow_vg
  window 10-15 11:01 -> 10-16 12:00  (24.98h, 1024 samples)
  equity mid    -141.98   bid  -155.82   (start +0.00, peak +106.45, min -169.35)
  equity flat (stale parts at 0.50, arm convention)  +1156.16
  equity CLOB-book   -93.28 (bid  -163.61)  [live order books t=12:00; 189 conds]
  equity hist       +510.95  (CLOB last-trade history; start +0.00, peak +510.95, covers 100%)
  STALE marks: $1426.44 of $1521.61 inventory (94%), 196/216 conds, worst age 32.2h

-- equity verdict --
  data/shadow        equity   +136.88 (bid   +100.00)   realized +330.52   maxDD $218.61   underwater  99%
  data/shadow_vg     equity   -141.98 (bid   -155.82)   realized +260.66   maxDD $215.41   underwater  99%
  equity winner (tape-mid): SYMMETRIC  ($136.88 vs $-141.98)
  equity winner (CLOB hist): SYMMETRIC  ($606.93 vs $510.95)

end of report
"""


def nodes(text, cohort=COHORT):
    secs = vc.sections(text)
    res = [vc.check_marker(cohort, 'data/post_settle_2026-10-15.txt'),
           vc.check_ledger(secs),
           vc.check_prereg(secs, cohort),
           vc.check_adjudicate(secs),
           vc.check_scorecard(secs),
           vc.check_equity(secs)]
    names = ['done+tail', 'ledger', 'prereg', 'adjudicate', 'scorecard', 'equity']
    return [(n, ok, d) for n, (ok, d) in zip(names, res)]


def setup(tmp, text):
    os.makedirs(os.path.join(tmp, 'data'), exist_ok=True)
    open(os.path.join(tmp, 'data/post_settle_2026-10-15.txt'), 'w').write(text)
    open(os.path.join(tmp, 'data/post_settle_2026-10-15.done'), 'w').write('2026-10-16 12:31:00\n')
    json.dump(dict(cohort=COHORT, time=1, n_open=186, n_resolved=186,
                   report='data/post_settle_2026-10-15.txt'),
              open(os.path.join(tmp, 'data/post_settle_2026-10-15.done.json'), 'w'))
    os.makedirs(os.path.join(tmp, 'data/prereg'), exist_ok=True)
    names = (
        'prereg_2026-10-14_data_shadow.json',
        'prereg_2026-10-14_data_shadow_vg.json',
        'prereg_2026-10-15_data_shadow.json',
        'prereg_2026-10-15_data_shadow_vg.json',
    )
    with open(os.path.join(tmp, 'data/prereg/SHA256SUMS.txt'), 'w') as fh:
        for name in names:
            fh.write('0' * 64 + '  data/prereg/' + name + '\n')
    os.chdir(tmp)


def main():
    tmp = tempfile.mkdtemp(prefix='verdict_check_test_')
    try:
        setup(tmp, GOOD)
        res = nodes(GOOD)
        for name, ok, detail in res:
            assert ok, f"good fixture failed node {name}: {detail}"
        tbl = vc.criterion1_table(vc.sections(GOOD), COHORT)
        assert len(tbl) == 2, f"expected 2 scored files, got {len(tbl)}"
        pl = vc.paired_lines(vc.sections(GOOD), COHORT)
        assert len(pl) == 2 and pl[0]['t'] == 2.10 and pl[1]['n'] == 106, pl
        assert tbl[0]['n'] == 93 and tbl[0]['model'] > 0 and tbl[0]['brier_n'] == 93, tbl[0]
        assert 27 < tbl[0]['lead'] < 28.5, f"lead should be ~27.6h, got {tbl[0]['lead']}"

        import io, contextlib

        def mutate(text):
            """Write the mutated report to the fixture path, then re-check it."""
            open('data/post_settle_2026-10-15.txt', 'w').write(text)
            return nodes(text)

        # node 1: tail must be 'end of report'
        _, ok, detail = mutate(GOOD.replace(
            'end of report', 'INCOMPLETE: failed steps -> equity_curve'))[0]
        assert not ok and 'end of report' in detail, detail
        open('data/post_settle_2026-10-15.txt', 'w').close()
        _, ok, detail = nodes('')[0]
        assert not ok and 'empty' in detail, detail
        open('data/post_settle_2026-10-15.txt', 'w').write(GOOD)

        # node 1: the marker must be an object for THIS cohort.
        marker = 'data/post_settle_2026-10-15.done.json'
        with open(marker, 'w') as fh:
            json.dump([], fh)
        _, ok, detail = nodes(GOOD)[0]
        assert not ok and 'not an object' in detail, detail
        with open(marker, 'w') as fh:
            json.dump(dict(cohort='2026-10-14T12:00:00Z', n_open=186,
                           n_resolved=186,
                           report='data/post_settle_2026-10-15.txt'), fh)
        _, ok, detail = nodes(GOOD)[0]
        assert not ok and 'does not match' in detail, detail
        json.dump(dict(cohort=COHORT, time=1, n_open=186, n_resolved=186,
                       report='data/post_settle_2026-10-15.txt'),
                  open(marker, 'w'))

        # node 2: a real ledger mismatch must fail
        bad = GOOD.replace('real mismatches: 0   stale-replay conds: 0   rounding-only: 99',
                           'real mismatches: 3   stale-replay conds: 0   rounding-only: 99')
        _, ok, detail = mutate(bad)[1]
        assert not ok and 'real=3' in detail, detail
        # node 2: summary lines without the two required arm headers must fail
        bad = GOOD.replace(
            '=== data/shadow_vg: events since 10-15 11:01:55 (state cycle 990, ev_size 1)\n', '')
        _, ok, detail = mutate(bad)[1]
        assert not ok and 'header' in detail, detail

        # node 3: model column empty -> criterion 1 has no sample
        _, ok, detail = mutate(GOOD.replace('model $ 760.44', 'model $   0.00')
                               .replace('model $ 680.10', 'model $   0.00'))[2]
        assert not ok and 'model column' in detail, detail
        # node 3: the pooled criterion-1 block missing
        _, ok, detail = mutate(GOOD.replace(
            '  pooled  n= 192  model 0.1271  market 0.1109  diff(model-market)'
            ' +0.0162  t=+2.76  -> MARKET BETTER\n', ''))[2]
        assert not ok and 'pooled' in detail, detail
        # node 3: a scored file without the paired model-vs-market line
        _, ok, detail = mutate(GOOD.replace(
            '  paired Brier (same resolved rows): model 0.1367 vs market 0.1180'
            '  n=93  diff(model-market) +0.0187  t=+2.10  -> MARKET BETTER\n', ''))[2]
        assert not ok and 'paired' in detail, detail
        # node 3: a post-close freeze without its exclusion note
        bad = GOOD.replace('  post-close rows excluded: 170 (cohort had already '
                           'ended when this file was frozen)\n', '')
        _, ok, detail = mutate(bad)[2]
        assert not ok and 'no exclusion' in detail, detail

        # node 4: missing A/B verdict line
        bad = GOOD.replace('  value-gate minus symmetric: $-45.03  -> SYMMETRIC WINS\n', '')
        _, ok, detail = mutate(bad)[3]
        assert not ok and 'A/B verdict' in detail, detail
        # node 4: a positive signed delta is valid (adjudicate prints $+N)
        positive = GOOD.replace(
            '---> REALIZED TOTAL (merges+settled) $+295.40   vs eq_wx $+700.00',
            '---> REALIZED TOTAL (merges+settled) $+250.37   vs eq_wx $+700.00')
        positive = positive.replace(
            '---> REALIZED TOTAL (merges+settled) $+250.37   vs eq_wx $+900.00',
            '---> REALIZED TOTAL (merges+settled) $+295.40   vs eq_wx $+900.00')
        positive = positive.replace(
            '  value-gate minus symmetric: $-45.03  -> SYMMETRIC WINS',
            '  value-gate minus symmetric: $+45.03  -> VALUE GATE WINS')
        _, ok, detail = mutate(positive)[3]
        assert ok, detail
        assert 'VALUE GATE' in detail, detail
        # node 4: delta must equal vg_total - sym_total
        bad = GOOD.replace('value-gate minus symmetric: $-45.03',
                           'value-gate minus symmetric: $-40.00')
        _, ok, detail = mutate(bad)[3]
        assert not ok and 'does not match totals' in detail, detail
        # node 4: winner text must agree with the sign of the delta
        bad = GOOD.replace('value-gate minus symmetric: $-45.03  -> SYMMETRIC WINS',
                           'value-gate minus symmetric: $-45.03  -> VALUE GATE WINS')
        _, ok, detail = mutate(bad)[3]
        assert not ok and 'contradicts delta' in detail, detail
        # node 4: an exact tie is a valid adjudicate outcome.
        tie = GOOD.replace(
            '---> REALIZED TOTAL (merges+settled) $+295.40   vs eq_wx $+700.00',
            '---> REALIZED TOTAL (merges+settled) $+250.37   vs eq_wx $+700.00')
        tie = tie.replace(
            '---> REALIZED TOTAL (merges+settled) $+250.37   vs eq_wx $+900.00',
            '---> REALIZED TOTAL (merges+settled) $+250.37   vs eq_wx $+900.00')
        tie = tie.replace(
            'value-gate minus symmetric: $-45.03  -> SYMMETRIC WINS',
            'value-gate minus symmetric: $+0.00  -> tie')
        _, ok, detail = mutate(tie)[3]
        assert ok and 'tie' in detail, detail

        # node 5: scorecard section removed
        start = GOOD.index('$ python3 scripts/gate_scorecard.py')
        end = GOOD.index('$ python3 scripts/equity_curve.py')
        _, ok, detail = mutate(GOOD[:start] + GOOD[end:])[4]
        assert not ok and 'missing' in detail, detail

        # node 6: winner lines missing
        bad = GOOD.replace('  equity winner (CLOB hist): SYMMETRIC  ($606.93 vs $510.95)\n', '')
        _, ok, detail = mutate(bad)[5]
        assert not ok and 'winner' in detail, detail

        # in-chain mode: node 1 is a pending marker, not a failure ...
        os.chdir(tmp)
        open('data/post_settle_2026-10-15.txt', 'w').write(GOOD)
        argv, sys.argv = sys.argv, ['verdict_check.py', '--in-chain',
                                    '--cohort', COHORT]
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = vc.main()
        finally:
            sys.argv = argv
        assert rc == 0, buf.getvalue()
        assert 'skipped in-chain' in buf.getvalue(), buf.getvalue()
        # ... but a real node failure still fails in-chain
        open('data/post_settle_2026-10-15.txt', 'w').write(
            GOOD.replace('Brier 0.0624', 'Brier XXXXX'))
        argv, sys.argv = sys.argv, ['verdict_check.py', '--in-chain',
                                    '--cohort', COHORT]
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = vc.main()
        finally:
            sys.argv = argv
        assert rc == 1 and 'NOT ACCEPTED' in buf.getvalue(), buf.getvalue()

        # the CLI path end to end: exit 0 with ACCEPTED on the clean report
        os.chdir(tmp)
        open('data/post_settle_2026-10-15.txt', 'w').write(GOOD)
        argv, sys.argv = sys.argv, ['verdict_check.py', '--cohort', COHORT]
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = vc.main()
        finally:
            sys.argv = argv
        out = buf.getvalue()
        assert rc == 0, out
        assert 'ACCEPTED (6/6 acceptance nodes)' in out, out
        assert 'criterion 1 raw table' in out, out
        assert 'criterion 1 pooled' in out and 'pooled  n= 192' in out, out

        print("ALL VERDICT-CHECK TESTS PASSED")
    finally:
        os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
