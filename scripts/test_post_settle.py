#!/usr/bin/env python3
"""Offline regression for the post-settlement watch (FINDINGS §69 / PLAN 4g).

The watcher must (a) count a cohort's DISTINCT conditions across both arms,
(b) only fire once the resolved fraction crosses the threshold, and (c) run the
frozen verdict sequence in order.  All three are pinned here with stubs -- the
real run happens automatically on settlement night.

Run: python3 scripts/test_post_settle.py
"""
import os, sys, json, tempfile, shutil
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import post_settle as ps

END = '2026-10-14T12:00:00Z'


def mkstate(path, positions):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(dict(positions=positions), open(path, 'w'))


def test_duplicate_key_state_fails_closed(tmp_path):
    arm = tmp_path / 'arm'
    arm.mkdir()
    (arm / 'state.json').write_text(
        '{"positions": {"0xc1": {"yes": 1, "no": 0, "end": "'
        + END + '"}}, "positions": {}}')
    with pytest.raises(ValueError):
        ps.cohort_status([str(arm)], END)
    with pytest.raises(ValueError):
        ps.discover_cohorts([str(arm)])


def test_select_prereg_files_fails_closed(tmp_path):
    good = tmp_path / 'good.json'
    good.write_text(json.dumps(dict(rows=[dict(end=END)])))
    unrelated = tmp_path / 'unrelated.json'
    unrelated.write_text(json.dumps(dict(rows=[dict(end='2026-09-01T12:00:00Z')])))
    bad = tmp_path / 'bad.json'
    bad.write_text('{"rows": [], "rows": [{"end": "' + END + '"}]}')

    files, errors = ps.select_prereg_files(END, prereg_dir=str(tmp_path))
    assert errors, 'a corrupt preregistration must not be silently skipped'
    assert str(good) in [os.path.abspath(f) for f in files], files
    assert str(unrelated) not in [os.path.abspath(f) for f in files], files

    files, errors = ps.select_prereg_files(
        END, prereg=str(tmp_path / 'missing*.json'), prereg_dir=str(tmp_path))
    assert not files and errors, (files, errors)


def main():
    d = tempfile.mkdtemp(prefix='post_settle_test_')
    try:
        a1 = os.path.join(d, 'arm1')
        a2 = os.path.join(d, 'arm2')
        mkstate(os.path.join(a1, 'state.json'), {
            '0xc1': dict(yes=5.0, no=0.0, end=END),
            '0xc2': dict(yes=0.0, no=3.0, end=END),
            '0xc3': dict(yes=1.0, no=0.0, end='2026-10-15T12:00:00Z'),  # other cohort
            '0xc4': dict(yes=0.0, no=0.0, end=END),                     # closed: ignored
        })
        mkstate(os.path.join(a2, 'state.json'), {
            '0xc1': dict(yes=2.0, no=0.0, end=END),     # same cond as arm1
            '0xc5': dict(yes=0.0, no=1.0, end=END),
        })
        winners = {'0xc1': {'yes': True, 'no': False}}
        real = ps.resolved_winner
        ps.resolved_winner = lambda c, mem=None: winners.get(c)
        try:
            n_open, n_res, rows = ps.cohort_status([a1, a2], END)
        finally:
            ps.resolved_winner = real
        # distinct conds: c1, c2, c5 -> 3 open, 1 resolved; rows: 4 (per arm)
        assert (n_open, n_res, len(rows)) == (3, 1, 4), (n_open, n_res, len(rows))
        print("cohort counting (distinct conds)     : OK")

        # One arm can settle a condition before the other.  The cohort must
        # count the condition resolved if EITHER arm has the settled marker;
        # the old first-arm-wins dedup could leave coverage below 100% forever.
        one = os.path.join(d, 'one')
        two = os.path.join(d, 'two')
        mkstate(os.path.join(one, 'state.json'), {
            '0xone': dict(yes=1.0, no=0.0, end=END),
        })
        mkstate(os.path.join(two, 'state.json'), {
            '0xone': dict(yes=0.0, no=0.0, end=END,
                           settled={'yes': True, 'ts': 1}),
        })
        real_winner = ps.resolved_winner
        ps.resolved_winner = lambda c, mem=None: None
        try:
            n_open, n_res, _ = ps.cohort_status([one, two], END)
        finally:
            ps.resolved_winner = real_winner
        assert (n_open, n_res) == (1, 1), (n_open, n_res)
        print("cohort counting: one-arm settled       : OK")

        # Future cohorts must not trigger CLOB fetches: market_due() is false
        # until the endDate (+1h grace), so a watch tick stays fast.
        future = '2027-01-01T12:00:00Z'
        mkstate(os.path.join(a1, 'state.json'), {
            '0xf1': dict(yes=1.0, no=0.0, end=future),
        })
        calls = []
        real_winner = ps.resolved_winner
        real_due = ps.market_due
        ps.resolved_winner = lambda c, mem=None: calls.append(c)
        ps.market_due = lambda end, now=None: False
        try:
            n_open, n_res, _ = ps.cohort_status([a1], future)
        finally:
            ps.resolved_winner = real_winner
            ps.market_due = real_due
        assert (n_open, n_res) == (1, 0), (n_open, n_res)
        assert calls == [], calls
        print("future cohort skips resolution fetch: OK")

        # a condition settled OUT of the book (zero size + `settled` marker)
        # must stay in the cohort and count as resolved -- otherwise each
        # resolution leaves the denominator and 80% is unreachable.
        mkstate(os.path.join(a1, 'state.json'), {
            '0xc1': dict(yes=5.0, no=0.0, end=END),
            '0xc2': dict(yes=0.0, no=3.0, end=END),
            '0xc3': dict(yes=1.0, no=0.0, end='2026-10-15T12:00:00Z'),  # other cohort
            '0xc4': dict(yes=0.0, no=0.0, end=END),                     # merged away
            '0xd1': dict(yes=0.0, no=0.0, end=END,
                         settled=dict(yes=False, ts=1)),               # settled: NO
            '0xd2': dict(yes=0.0, no=0.0, end=END,
                         settled=dict(yes=True, ts=1)),                # settled: YES
        })
        ps.resolved_winner = lambda c, mem=None: winners.get(c)
        try:
            n_open, n_res, _ = ps.cohort_status([a1], END)
        finally:
            ps.resolved_winner = real
        # distinct held conds: c1, c2 (open) + d1, d2 (settled) = 4; resolved: c1, d1, d2
        assert (n_open, n_res) == (4, 3), (n_open, n_res)
        assert abs(n_res / n_open - 0.75) < 1e-9
        print("settled-out conditions stay in cohort: OK")

        # A late print can reopen the SAME arm after settle() zeroed it.  The
        # settled marker must not hide the new live shares: the condition is
        # unresolved until the next settle, and the final marker must rerun.
        a3 = os.path.join(d, 'arm3')
        mkstate(os.path.join(a3, 'state.json'), {
            '0xr1': dict(yes=5.0, no=0.0, end=END,
                         settled=dict(yes=True, ts=1)),
            '0xr2': dict(yes=0.0, no=0.0, end=END,
                         settled=dict(yes=False, ts=1)),
        })
        ps.resolved_winner = lambda c, mem=None: None
        try:
            n_open, n_res, _ = ps.cohort_status([a3], END)
        finally:
            ps.resolved_winner = real
        assert (n_open, n_res) == (2, 1), (n_open, n_res)
        print("reopened settled position stays open : OK")

        # auto-discovery: cohorts come from the books (open positions OR settled
        # markers); a fully-merged condition set contributes nothing.
        found = ps.discover_cohorts([a1, a2])
        assert found == ['2026-10-14T12:00:00Z', '2026-10-15T12:00:00Z'], found
        print("cohorts auto-discovered from book  : OK")

        # pipeline order with stubbed subprocess: the frozen 4g sequence
        calls = []
        class R:
            returncode = 0; stdout = 'ok\n'; stderr = ''
        real_run = ps.subprocess.run
        ps.subprocess.run = lambda cmd, **kw: (calls.append(cmd), R())[1]
        out = os.path.join(d, 'report.txt')
        pre = os.path.join(d, 'prereg.json')
        open(pre, 'w').write('{}')
        try:
            _p, fails = ps.run_pipeline(END, [a1, a2], out, prereg=pre)
        finally:
            ps.subprocess.run = real_run
        assert fails == [], fails
        script_seq = [c[1] for c in calls]
        assert script_seq == [
            'scripts/ledger_audit.py',                      # node 0: ledger must reconcile (§71)
            'scripts/reconcile_settle.py', 'scripts/reconcile_settle.py',
            'scripts/preregister_settle.py',
            'scripts/criterion1.py',                        # 64.3 criterion 1, pooled (§84)
            'scripts/cohort_mark.py', 'scripts/cohort_mark.py',
            'scripts/adjudicate.py',
            'scripts/gate_scorecard.py',                    # 64.3 fifth command (gate tail errors)
            'scripts/equity_curve.py',
            'scripts/verdict_check.py'], script_seq           # in-report acceptance self-check (§83)
        assert '--in-chain' in calls[-1] and '--report' in calls[-1], calls[-1]
        assert calls[-1][calls[-1].index('--report') + 1] == out + '.tmp', \
            'in-chain self-check must read the report being generated, not the old one'
        assert '--json' in calls[0], calls
        assert '--verify' in calls[3] and '--equity-live' in calls[7], calls
        assert '--days' in calls[8], calls
        assert '--clob-history' in calls[9], calls
        body = open(out).read()
        assert 'POST-SETTLEMENT VERDICT' in body and END in body
        assert body.count('$ python3') == len(calls), body[:400]
        assert 'end of report' in body and 'INCOMPLETE' not in body

        # A re-run (--force) must not destroy the PREVIOUS report when a step
        # fails: the 100% FINAL re-run is exactly such a re-run, and losing the
        # last good report there would be unrecoverable.
        with open(out, 'w') as fh:
            fh.write('OLD REPORT\n')
        class RF:
            returncode = 1; stdout = ''; stderr = 'boom'
        fcalls = []
        ps.subprocess.run = lambda cmd, **kw: (fcalls.append(cmd), RF())[1]
        try:
            _p, fails2 = ps.run_pipeline(END, [a1, a2], out, prereg=pre)
        finally:
            ps.subprocess.run = real_run
        assert fails2, 'failing pipeline must report failures'
        assert open(out).read() == 'OLD REPORT\n', 'failed re-run must keep the old report'
        print("failed re-run preserves previous report: OK")
        # a failing step must surface as INCOMPLETE (no .done written by main)
        class RF:
            returncode = 3; stdout = 'boom\n'; stderr = 'traceback'
        ps.subprocess.run = lambda cmd, **kw: RF()
        try:
            _p2, fails2 = ps.run_pipeline(END, [a1, a2], out, prereg=pre)
        finally:
            ps.subprocess.run = real_run
        # the self-check is evidence, not a gate: every failing HARD step is
        # listed, the soft step's rc is recorded but not fatal
        assert len(fails2) == len(calls) - 1, fails2
        assert 'verdict_check' not in fails2, fails2
        body2 = open(out + '.tmp').read()
        assert 'INCOMPLETE' in body2 and 'end of report' not in body2
        assert '[soft step: rc=3' in body2, body2[-800:]
        print("pipeline order + report file         : OK")
        print("failing step -> INCOMPLETE, retry    : OK")

        # Two pipelines for the SAME cohort must never share a tmp path: a
        # manual --force while the watcher fires used to make one of them
        # crash at os.replace (tmp already consumed) and could leave the other
        # report's embedded self-check truncated.
        import fcntl
        open(out, 'w').write('OLD REPORT\n')
        lock = open(out + '.lock', 'w')
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        busy_calls = []
        ps.subprocess.run = lambda cmd, **kw: (busy_calls.append(cmd), R())[1]
        try:
            _pb, busy = ps.run_pipeline(END, [a1, a2], out, prereg=pre)
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            lock.close()
            ps.subprocess.run = real_run
        assert busy == ['busy'], busy
        assert busy_calls == [], busy_calls
        assert open(out).read() == 'OLD REPORT\n'
        print("concurrent pipeline is locked out        : OK")

        # 80% report is not final: at 100% coverage the watcher must rerun
        # once to freeze terminal values -- and then stop.  Before this, a
        # .done written at the trigger made the daemon skip the cohort forever,
        # so the FINAL freeze depended on someone remembering a manual --force.
        assert ps.needs_run(100, 79, 0.8) == (False, 'waiting')
        run, why = ps.needs_run(178, 143, 0.8)
        assert run and why == '80% trigger', (run, why)
        early = {'n_open': 178, 'n_resolved': 151, 'final': False}
        assert ps.needs_run(178, 165, 0.8, done=early) == (False, 'awaiting final')
        run, why = ps.needs_run(178, 178, 0.8, done=early)
        assert run and why == '100% final freeze', (run, why)
        assert ps.needs_run(178, 178, 0.8,
                            done={'n_open': 178, 'n_resolved': 178, 'final': True}) == \
            (False, 'done')
        # A final marker must not hide a later regression in the cohort (new
        # fills after the freeze reopened positions, or a condition vanished).
        run, why = ps.needs_run(
            178, 170, 0.8,
            done={'n_open': 178, 'n_resolved': 178, 'final': True})
        assert run and why == 'final marker stale', (run, why)
        # A new-code final marker always carries frozen counts.  If they are
        # missing, the marker cannot prove terminal coverage -> rerun.
        run, why = ps.needs_run(178, 178, 0.8, done={'final': True})
        assert run and why == 'final marker missing counts', (run, why)
        # A marker without `final` is not terminal, even when its stored counts
        # happen to be equal.  At 100% coverage it must be rebuilt by new code.
        run, why = ps.needs_run(
            178, 178, 0.8,
            done={'n_open': 178, 'n_resolved': 151})
        assert run and why == 'legacy marker final freeze', (run, why)
        # `final=true` is necessary but not sufficient: the frozen counts must
        # also prove that every held condition was resolved.
        run, why = ps.needs_run(
            178, 178, 0.8,
            done={'n_open': 178, 'n_resolved': 151, 'final': True})
        assert run and why == 'invalid final marker counts', (run, why)
        # A corrupt/unreadable .done.json must not be treated as a valid final
        # marker.  Wait until the threshold, then rerun and replace it.
        assert ps.needs_run(10, 5, 0.8,
                            done={'corrupt': True}) == (False, 'corrupt marker; waiting')
        run, why = ps.needs_run(10, 10, 0.8, done={'corrupt': True})
        assert run and why == 'corrupt marker rerun', (run, why)
        assert ps.needs_run(0, 0, 0.8) == (False, 'no positions')
        assert ps.needs_run(178, 10, 0.8, force=True) == (True, 'force')
        print("100% final freeze is automatic       : OK")

        # End-to-end main() wiring: a .done written at <100% must be promoted
        # by the NEXT tick at 100% coverage, and the rewritten marker must say
        # final=true.  This catches wiring bugs that a needs_run() unit test
        # would miss (marker read, run_pipeline call, marker write).
        tag = '2099-12-31'
        cohort = tag + 'T12:00:00Z'
        mout = os.path.join('data', f'post_settle_{tag}.txt')
        mdone = os.path.join('data', f'post_settle_{tag}.done')
        mjson = mdone + '.json'
        for p_ in (mout, mdone, mjson, mout + '.lock'):
            try:
                os.unlink(p_)
            except FileNotFoundError:
                pass
        open(mdone, 'w').write('old\n')
        json.dump(dict(cohort=cohort, n_open=10, n_resolved=8, final=False),
                  open(mjson, 'w'))
        main_calls = []
        real_status = ps.cohort_status
        real_pipeline = ps.run_pipeline
        real_accept = ps.acceptance_check
        real_argv = sys.argv
        ps.cohort_status = lambda dirs, end, mem=None: (10, 10, [])
        def fake_marker_pipeline(*args, **kwargs):
            main_calls.append(args)
            open(mout, 'w').write('POST-SETTLEMENT VERDICT\nend of report\n')
            return mout, []

        ps.run_pipeline = fake_marker_pipeline
        ps.acceptance_check = lambda *a, **k: (0, 'ACCEPTED (6/6 acceptance nodes)', [])
        sys.argv = ['post_settle.py', '--cohort', cohort]
        try:
            ps.main()
            marker = json.load(open(mjson))
            assert marker['final'] is True and marker['n_resolved'] == 10, marker
            assert len(main_calls) == 1, main_calls
        finally:
            sys.argv = real_argv
            ps.cohort_status = real_status
            ps.run_pipeline = real_pipeline
            ps.acceptance_check = real_accept
            for p_ in (mout, mdone, mjson, mout + '.lock'):
                try:
                    os.unlink(p_)
                except FileNotFoundError:
                    pass
        print("main() promotes an 80% marker at 100%   : OK")

        # post-marker acceptance line: the daemon log must carry the six-node
        # result, and a failing check must print loudly (not just a bare rc)
        class RA:
            returncode = 0
            stdout = 'verdict check  cohort=X\n  [ok  ] 1 done & tail  n_open=1\nACCEPTED (6/6 acceptance nodes)\n'
        ps.subprocess.run = lambda cmd, **kw: RA()
        try:
            rc, line, full = ps.acceptance_check(END)
        finally:
            ps.subprocess.run = real_run
        assert rc == 0 and line == 'ACCEPTED (6/6 acceptance nodes)', (rc, line)

        class RB:
            returncode = 1
            stdout = 'verdict check  cohort=X\n  [FAIL] 3 prereg verify  model column is empty\nNOT ACCEPTED (1 failing node(s))\n'
        ps.subprocess.run = lambda cmd, **kw: RB()
        try:
            rc, line, full = ps.acceptance_check(END)
        finally:
            ps.subprocess.run = real_run
        assert rc == 1 and line.startswith('NOT ACCEPTED'), (rc, line)
        assert any('FAIL' in l for l in full)
        print("post-marker acceptance line          : OK")

        # default prereg selection must be CONTENT-based: a registration frozen
        # on an earlier date (name `..._2026-10-13_...`) can price this cohort
        # and must be picked up; an unrelated cohort's file must be skipped.
        # A filename glob silently dropped the former -> the frozen
        # model-vs-market check (64.3 criterion 1) vanished from the report.
        pdf = os.path.join(d, 'prereg_dir')
        os.makedirs(pdf, exist_ok=True)
        json.dump(dict(rows=[dict(end=END)]),
                  open(os.path.join(pdf, 'prereg_2026-10-13_t1630_shadow.json'), 'w'))
        json.dump(dict(rows=[dict(end='2026-09-01T12:00:00Z')]),
                  open(os.path.join(pdf, 'prereg_2026-09-01_shadow.json'), 'w'))
        calls2 = []

        class R2:
            returncode = 0; stdout = 'ok\n'; stderr = ''
        real_run2 = ps.subprocess.run
        ps.subprocess.run = lambda cmd, **kw: (calls2.append(cmd), R2())[1]
        real_predir = ps.PREREG_DIR
        ps.PREREG_DIR = pdf
        try:
            _p3, fails3 = ps.run_pipeline(END, [a1], os.path.join(d, 'report2.txt'))
        finally:
            ps.subprocess.run = real_run2
            ps.PREREG_DIR = real_predir
        assert fails3 == [], fails3
        vcalls = [c for c in calls2 if 'preregister_settle.py' in c[1]]
        assert len(vcalls) == 1, vcalls
        assert 'prereg_2026-10-13_t1630_shadow.json' in vcalls[0][-1], vcalls
        print("prereg picked by row content         : OK")
    finally:
        shutil.rmtree(d)
    print("\nALL POST-SETTLE TESTS PASSED")


if __name__ == '__main__':
    main()


def test_acceptance_failure_does_not_write_done(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs('data')
    monkeypatch.setattr(sys, 'argv', ['post_settle.py', '--cohort', END])
    monkeypatch.setattr(ps, 'cohort_status', lambda *a, **k: (1, 1, []))
    tag = END[:10]
    done = f'data/post_settle_{tag}.done'
    seen = []
    def fake_pipeline(cohort, arm_dirs, out_path, prereg=None, python='python3'):
        open(out_path, 'w').write('POST-SETTLEMENT VERDICT\nend of report\n')
        return out_path, []
    def fake_acceptance(cohort, *args, **kwargs):
        seen.append(os.path.exists(done))
        return 1, 'NOT ACCEPTED (1 failing node(s))', []
    monkeypatch.setattr(ps, 'run_pipeline', fake_pipeline)
    monkeypatch.setattr(ps, 'acceptance_check', fake_acceptance)
    ps.main()
    assert seen and seen[0] is False, seen
    assert not os.path.exists(done)
    assert not os.path.exists(done + '.json')


def test_post_marker_acceptance_failure_removes_done(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs('data')
    monkeypatch.setattr(sys, 'argv', ['post_settle.py', '--cohort', END])
    monkeypatch.setattr(ps, 'cohort_status', lambda *a, **k: (1, 1, []))
    tag = END[:10]
    done = f'data/post_settle_{tag}.done'
    calls = []
    def fake_pipeline(cohort, arm_dirs, out_path, prereg=None, python='python3'):
        open(out_path, 'w').write('POST-SETTLEMENT VERDICT\nend of report\n')
        return out_path, []
    def fake_acceptance(cohort, *args, **kwargs):
        calls.append(os.path.exists(done))
        if len(calls) == 1:
            return 0, 'ACCEPTED (6/6 acceptance nodes)', []
        return 1, 'NOT ACCEPTED (1 failing node(s))', []
    monkeypatch.setattr(ps, 'run_pipeline', fake_pipeline)
    monkeypatch.setattr(ps, 'acceptance_check', fake_acceptance)
    ps.main()
    assert calls == [False, True], calls
    assert not os.path.exists(done)
    assert not os.path.exists(done + '.json')


def test_success_appends_final_acceptance_and_writes_done(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs('data')
    monkeypatch.setattr(sys, 'argv', ['post_settle.py', '--cohort', END])
    monkeypatch.setattr(ps, 'cohort_status', lambda *a, **k: (1, 1, []))
    tag = END[:10]
    report = f'data/post_settle_{tag}.txt'
    done = f'data/post_settle_{tag}.done'
    seen = []
    marker_final_during_acceptance = []
    def fake_pipeline(cohort, arm_dirs, out_path, prereg=None, python='python3'):
        open(out_path, 'w').write('POST-SETTLEMENT VERDICT\nend of report\n')
        return out_path, []
    def fake_acceptance(cohort, *args, **kwargs):
        seen.append(os.path.exists(done))
        if os.path.exists(done + '.json'):
            marker_final_during_acceptance.append(
                json.load(open(done + '.json')).get('final'))
        return 0, 'ACCEPTED (6/6 acceptance nodes)', []
    monkeypatch.setattr(ps, 'run_pipeline', fake_pipeline)
    monkeypatch.setattr(ps, 'acceptance_check', fake_acceptance)
    ps.main()
    assert seen[0] is False and seen[-1] is True, seen
    assert marker_final_during_acceptance == [False], marker_final_during_acceptance
    assert os.path.exists(done)
    assert json.load(open(done + '.json'))['final'] is True
    text = open(report).read()
    assert 'FINAL ACCEPTANCE: ACCEPTED (6/6 acceptance nodes)' in text
    assert [line for line in text.splitlines() if line.strip()][-1] == 'end of report'


def test_acceptance_check_can_run_in_chain_before_marker(monkeypatch):
    calls = []
    class R:
        returncode = 0
        stdout = 'ACCEPTED (6/6 acceptance nodes)\n'
    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return R()
    monkeypatch.setattr(ps.subprocess, 'run', fake_run)
    rc, line, _ = ps.acceptance_check(
        END, in_chain=True, report='data/report.txt')
    assert rc == 0 and line.startswith('ACCEPTED'), (rc, line)
    assert '--in-chain' in calls[0]
    assert calls[0][calls[0].index('--report') + 1] == 'data/report.txt'
