#!/usr/bin/env python3
"""Offline regression for batch_summary (E-milestone readout).

Run: python3 scripts/test_batch_summary.py
"""
import json, os, sys
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import batch_summary as bs

REPORT = """
--- verdict (realized+settled, NOT eq_wx) ---
  data/shadow          realized $+361.47   merge $+557.63  settled $+0.00  (0 settled)
  data/shadow_vg       realized $+154.03   merge $+499.57  settled $+3.57  (6 settled)
  capital view (overlap window, from 10-14 11:04): +13.49% vs +8.84%  -> SYMMETRIC WINS ON CAPITAL
  value-gate minus symmetric: $-207.44  -> SYMMETRIC WINS
Brier 0.0623   (uniform-prior baseline 0.0826)   lower is better
 min_p  dead_n  dead_won  locked_n  locked_lost  contested
  0.02    2509         4         0            0       2122
  --- criterion 1 pooled (model vs market, paired) ---
  pooled  n=228  model 0.2144  market 0.1559  diff(model-market) +0.0585  t=+4.77  -> MARKET BETTER
  [ok  ] 5 gate scorecard  Brier 0.0623; min_p 0.02: dead 4/2509 WON, locked-lost 0; 13 catastrophic row(s) listed
ACCEPTED (6/6 acceptance nodes)
"""


def row(cohort, c1=True, acc=True):
    r = dict(cohort=cohort, sym_realized=100.0, vg_realized=50.0, delta=50.0,
             accept='6/6' if acc else 'no', delta_verdict='SYMMETRIC WINS',
             coverage_pct=100.0)
    if c1:
        r['c1_verdict'] = 'MARKET BETTER'
    return r


def test_cohort_coverage_reopened_position_is_not_resolved(tmp_path):
    arm = tmp_path / 'arm'
    arm.mkdir()
    (arm / 'state.json').write_text(json.dumps(dict(positions={
        '0xc1': dict(yes=2.0, no=0.0, end='COH',
                     settled={'yes': True, 'ts': 1}),
    })))
    res, tot = bs.cohort_coverage('COH', arms=(str(arm),))
    assert (res, tot) == (0, 1), (res, tot)


def test_cohort_coverage_rejects_duplicate_state_keys(tmp_path):
    arm = tmp_path / 'arm'
    arm.mkdir()
    (arm / 'state.json').write_text(
        '{"positions": {}, "positions": {"0xc1": {"yes": 1, "end": "COH"}}}')
    with pytest.raises(ValueError):
        bs.cohort_coverage('COH', arms=(str(arm),))


def test_cohort_batch_pnl_rejects_bad_event_line(tmp_path):
    arm = tmp_path / 'arm'
    arm.mkdir()
    (arm / 'state.json').write_text(json.dumps(dict(started=0)))
    (arm / 'events.jsonl').write_text('{"ev": "fill", "ev": "merge"}\n')
    prints = tmp_path / 'prints.jsonl'
    prints.write_text('')
    with pytest.raises(ValueError):
        bs.cohort_batch_pnl('COH', arms=(str(arm), str(arm)),
                            prints=(str(prints),), ends={})


def test_conclusion_ready_requires_delta_for_every_batch(monkeypatch):
    rows = [row(f'2026-10-{d}T12:00:00Z') for d in range(15, 19)]
    rows[0]['batch_delta'] = 10.0

    def missing(*_args, **_kwargs):
        raise RuntimeError('no replay')

    monkeypatch.setattr(bs, 'cohort_batch_pnl', missing)
    ok, why = bs.conclusion_ready(rows)
    assert not ok and 'delta' in why, why


def main():
    # load_batches must reject a truncated report / corrupt marker rather than
    # letting the final gate count it.  Exercise the parser through a tiny
    # temporary data directory.
    import tempfile
    real = os.getcwd()
    with tempfile.TemporaryDirectory() as d:
        try:
            os.chdir(d)
            os.makedirs('data')
            base = 'data/post_settle_2026-10-15'
            open(base + '.txt', 'w').write(REPORT)
            open(base + '.done', 'w').write('now\n')
            json.dump(dict(cohort='2026-10-15T12:00:00Z', report=base + '.txt'),
                      open(base + '.done.json', 'w'))
            assert len(bs.load_batches()) == 0, 'truncated report accepted'
            open(base + '.txt', 'a').write('end of report\n')
            assert len(bs.load_batches()) == 1, 'complete report rejected'
            open(base + '.done.json', 'w').write('{bad')
            assert len(bs.load_batches()) == 0, 'corrupt marker accepted'
            os.remove(base + '.done.json')
            os.remove(base + '.txt')
            os.makedirs(base + '.txt')
            assert len(bs.load_batches()) == 0, 'directory report accepted'
        finally:
            os.chdir(real)
    p = bs.parse_report(REPORT)
    assert p['sym_realized'] == 361.47 and p['vg_realized'] == 154.03, p
    assert abs(p['delta'] - 207.44) < 1e-9, p
    assert p['cap_sym_pct'] == 13.49 and p['cap_vg_pct'] == 8.84
    assert p['c1_n'] == 228 and p['c1_diff'] == 0.0585 and p['c1_t'] == 4.77
    assert p['c1_verdict'] == 'MARKET BETTER'
    assert p['accept'] == '6/6'
    assert p['brier'] == 0.0623
    assert p['dead_won_002'] == 4 and p['dead_n_002'] == 2509 and p['locked_lost_002'] == 0
    assert p['delta_verdict'] == 'SYMMETRIC WINS'
    print("parse_report: all fields                     : OK")

    # 10-16 report format: criterion1 prints "n= 48"/"t=+2.78" (space after =)
    REPORT2 = REPORT.replace("pooled  n=228  model 0.2144  market 0.1559  diff(model-market) +0.0585  t=+4.77",
                             "pooled  n= 48  model 0.2098  market 0.1205  diff(model-market) +0.0893  t=+2.78")
    p2 = bs.parse_report(REPORT2)
    assert p2['c1_n'] == 48 and p2['c1_t'] == 2.78 and p2['c1_diff'] == 0.0893, p2
    assert p2['c1_verdict'] == 'MARKET BETTER'
    print("parse_report: n= 48 spaced format            : OK")

    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c')])
    assert not ok and '3/4' in why, why
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), row('d')])
    assert ok, why
    # legacy 10-14 style batch (no c1/accept fields) + 3 modern good ones
    legacy = dict(cohort='2026-10-14T12:00:00Z', sym_realized=1.0,
                  vg_realized=0.5, delta=0.5,
                  delta_verdict='SYMMETRIC WINS', coverage_pct=100.0)
    ok, why = bs.conclusion_ready([legacy, row('b'), row('c'), row('d')])
    assert ok, why
    bad = row('e'); bad['c1_verdict'] = 'MODEL BETTER'; bad['c1_t'] = 2.5
    ok, why = bs.conclusion_ready([legacy, row('b'), row('c'), bad])
    assert not ok and 'MODEL BETTER' in why, why
    # Insignificant model direction is not a contradiction.  This mirrors
    # final_audit and prevents n=12 noise (10-22 t=-1.18) from blocking.
    noise = row('n'); noise['c1_verdict'] = 'MODEL better but insignificant (|t|<2)'
    noise['c1_t'] = -1.18
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), noise])
    assert ok, why
    # The operator selected symmetric-only deployment.  A negative legacy
    # A/B batch delta must stay visible but must not block that desk; all
    # other evidence gates (coverage, 6/6, criterion-1) still apply.
    neg = row('neg'); neg['batch_delta'] = -12.0
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), neg],
                                  symmetric_only=True)
    assert ok and 'symmetric-only' in why, why
    bad_sym = row('bad_sym'); bad_sym['batch_delta'] = -12.0
    bad_sym['coverage_pct'] = 99.0
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), bad_sym],
                                  symmetric_only=True)
    assert not ok and 'coverage' in why, why
    # report writes lowercase "MARKET better but insignificant" when |t|<2;
    # same direction, must not be read as a contradiction (10-17/18/19).
    lower = row('l'); lower['c1_verdict'] = 'MARKET better but insignificant (|t|<2)'
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), lower])
    assert ok, why
    bad2 = row('f'); bad2['accept'] = '5/6'
    ok, why = bs.conclusion_ready([legacy, row('b'), row('c'), bad2])
    assert not ok and 'acceptance' in why, why
    no_c1 = row('2026-10-16T12:00:00Z', c1=False)
    ok, why = bs.conclusion_ready([legacy, row('b'), row('c'), no_c1])
    assert not ok and 'criterion1' in why, why
    # A modern batch with no acceptance block must fail, not be ignored.
    modern_no = row('2026-10-15T12:00:00Z', acc=False)
    ok, why = bs.conclusion_ready([legacy, row('b'), row('c'), modern_no])
    assert not ok and 'acceptance' in why, why
    missing_acc = row('2026-10-17T12:00:00Z')
    missing_acc.pop('accept')
    ok, why = bs.conclusion_ready([legacy, row('b'), row('c'), missing_acc])
    assert not ok and 'acceptance' in why, why
    cov = row('g'); cov['coverage_pct'] = 99.0
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), cov])
    assert not ok and 'coverage' in why, why
    cov['coverage_pct'] = 100.0
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), cov])
    assert ok, why
    # 1999/2000 = 99.95% rounds to 100.0 for display; the gate must still fail.
    near = row('near')
    near.update(coverage_pct=100.0, coverage_resolved=1999, coverage_total=2000)
    assert not bs.coverage_complete(near)
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), near])
    assert not ok and 'coverage' in why, why
    unknown = row('unknown'); unknown.pop('coverage_pct')
    assert not bs.coverage_complete(unknown)
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), unknown])
    assert not ok and 'coverage' in why, why
    # The report's delta_verdict is ERA-CUMULATIVE; the batch's own outcome is
    # batch_delta.  Regression: a batch can read "VALUE GATE WINS" cumulatively
    # while symmetric won the batch itself (10-18 precedent, CONCLUSION §2).
    mixed = row('h'); mixed['delta_verdict'] = 'VALUE GATE WINS'; mixed['batch_delta'] = 12.0
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), mixed])
    assert ok, why
    vgbatch = row('i'); vgbatch['delta_verdict'] = 'SYMMETRIC WINS'; vgbatch['batch_delta'] = -12.0
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), vgbatch])
    assert not ok and 'delta' in why, why
    print("conclusion_ready: batch delta beats cumulative verdict : OK")
    # Δbatch must come from the print-size-capped replay (the ledger the
    # conclusions quote), not from live events.jsonl which still carries the
    # replayed-print duplicates found on 10-18 (CONCLUSION §1 note).
    import tempfile, json as _json
    with tempfile.TemporaryDirectory() as td:
        for arm, evs in (('a', [
                dict(ev='fill', ts=10, print_ts=100, cond='0x1', leg='yes', size=5.0, price=0.5),
                dict(ev='fill', ts=11, print_ts=100, cond='0x1', leg='yes', size=5.0, price=0.5),
                dict(ev='settle', ts=200, cond='0x1', yes=10.0, no=0.0, payout=10.0)]),
                ('b', [
                dict(ev='fill', ts=12, print_ts=200, cond='0x2', leg='yes', size=1.0, price=0.4),
                dict(ev='settle', ts=201, cond='0x2', yes=1.0, no=0.0, payout=0.0)])):
            d = os.path.join(td, arm); os.makedirs(d)
            _json.dump(dict(started=0), open(os.path.join(d, 'state.json'), 'w'))
            with open(os.path.join(d, 'events.jsonl'), 'w') as fh:
                for e in evs:
                    fh.write(_json.dumps(e) + '\n')
        pf = os.path.join(td, 'prints.jsonl')
        with open(pf, 'w') as fh:
            fh.write(_json.dumps(dict(ts=100, cond='0x1', asset='t1', price=0.5, size=1.0, side='SELL')) + '\n')
            fh.write(_json.dumps(dict(ts=200, cond='0x2', asset='t2', price=0.4, size=1.0, side='SELL')) + '\n')
        sy, vg = bs.cohort_batch_pnl('COH', arms=(os.path.join(td, 'a'), os.path.join(td, 'b')),
                                     prints=(pf,), ends={'0x1': 'COH', '0x2': 'COH'})
        # capped: sym +0.5 (1 share @0.5 pays 1) ; vg -0.4 ; delta +0.9
        assert abs(sy - 0.5) < 1e-6 and abs(vg + 0.4) < 1e-6, (sy, vg)
        assert abs((sy - vg) - 0.9) < 1e-6, (sy, vg)
    print("cohort_batch_pnl: print-size-capped replay    : OK")

    # Coverage is a condition-level fact across BOTH arms.  If one arm has
    # already settled a market while the other still shows an open position,
    # the condition is resolved; otherwise a cohort can never reach 100%.
    import tempfile, json as _json
    with tempfile.TemporaryDirectory() as td:
        a, b = os.path.join(td, 'a'), os.path.join(td, 'b')
        os.makedirs(a); os.makedirs(b)
        _json.dump(dict(positions={
            '0xc1': dict(yes=1.0, no=0.0, end='COH'),
            '0xc2': dict(yes=0.0, no=0.0, end='COH',
                         settled={'yes': True, 'ts': 1}),
        }), open(os.path.join(a, 'state.json'), 'w'))
        _json.dump(dict(positions={
            '0xc1': dict(yes=0.0, no=0.0, end='COH',
                         settled={'yes': False, 'no': True, 'ts': 2}),
            '0xc2': dict(yes=1.0, no=0.0, end='COH'),
            '0xc3': dict(yes=1.0, no=0.0, end='COH'),
        }), open(os.path.join(b, 'state.json'), 'w'))
        res, tot = bs.cohort_coverage('COH', arms=(a, b))
        assert (res, tot) == (2, 3), (res, tot)
    print("cohort_coverage: settled in either arm        : OK")
    print("conclusion_ready: gate matrix                  : OK")

    def frow(cohort, bd, cov=100.0):
        r = row(cohort)
        r['batch_delta'] = bd
        r['coverage_pct'] = cov
        return r
    six = [frow('a', 10), frow('b', 20), frow('c', 30), frow('d', -5),
           frow('e', -7), frow('f', -9)]
    ok, why = bs.final_gate(six)
    assert ok and '3:3' in why and '门控可能有优势' in why, why
    four_two = [frow('a', 10), frow('b', 20), frow('c', 30), frow('d', -5),
                frow('e', 7), frow('f', -9)]
    ok, why = bs.final_gate(four_two)
    assert ok and '无稳定优势' in why, why
    six[0]['coverage_pct'] = 99.0
    ok, why = bs.final_gate(six)
    assert not ok and 'coverage' in why, why
    six[0]['coverage_pct'] = 100.0
    zero = [dict(r) for r in six]
    zero[0]['batch_delta'] = 0.0
    ok, why = bs.final_gate(zero)
    assert not ok and 'zero' in why, why
    # Criterion-1 verdict text is case-insensitive; a lowercase MODEL BETTER
    # must still trigger the recheck gate.
    flip = [dict(r) for r in six]
    flip[0]['c1_verdict'] = 'model better'
    flip[0]['c1_t'] = 2.5
    ok, why = bs.final_gate(flip)
    assert not ok and 'MODEL BETTER' in why, why
    eight = four_two + [frow('g', 11), frow('h', 12)]
    ok, why = bs.final_gate(eight)
    assert ok and '同向' in why, why
    eight[-1]['batch_delta'] = -12
    ok, why = bs.final_gate(eight)
    assert ok and '冲突' in why, why
    # final_gate must be self-sufficient: callers pass load_batches() output,
    # which has no batch_delta/coverage_pct until enriched.  Silently returning
    # "batches N/6" for a full set would block FINAL with a misleading reason.
    plain = [dict(cohort=f'p{i}', accept='6/6', c1_verdict='MARKET BETTER')
             for i in range(6)]
    deltas = {f'p{i}': d for i, d in enumerate([10, 20, 30, -5, -7, -9])}
    real_pnl, real_cov = bs.cohort_batch_pnl, bs.cohort_coverage
    bs.cohort_batch_pnl = lambda c, **kw: (deltas[c], 0.0) if deltas[c] > 0 else (0.0, -deltas[c])
    bs.cohort_coverage = lambda c: (1, 1)
    try:
        ok, why = bs.final_gate(plain)
    finally:
        bs.cohort_batch_pnl, bs.cohort_coverage = real_pnl, real_cov
    assert ok and '3:3' in why, (ok, why)
    # Only the pre-registered 8 cohorts (10-14..10-21) may decide FINAL.
    # A later cohort (e.g. 10-22) appearing in load_batches() must be ignored,
    # otherwise its direction could be misread as a "clean batch conflict".
    iso = [frow(f'2026-10-{d}T12:00:00Z', bd) for d, bd in
           zip(range(14, 22), [10, 20, 30, -5, 7, -9, 11, 12])]
    iso.append(frow('2026-10-22T12:00:00Z', -50))
    ok, why = bs.final_gate(iso)
    assert ok and '同向' in why, why
    assert '10-22' not in why, why
    missing = [r for r in iso if r['cohort'] != '2026-10-21T12:00:00Z']
    ok, why = bs.final_gate(missing)
    assert not ok and '8' in why, why
    print("final_gate: designated 8 cohorts only     : OK")
    print("final_gate: self-enriches rows            : OK")
    print("final_gate: 3:3 / 4:2 / coverage          : OK")
    print("ALL BATCH_SUMMARY TESTS PASSED")


if __name__ == '__main__':
    main()


def test_load_batches_marks_terminal_marker_requirements(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs('data')
    for tag, final, n_res, n_open in (
            ('2026-10-15', False, 167, 186),
            ('2026-10-16', True, 203, 203),
            ('2026-10-17', True, 167, 186),
            ('2026-10-18', None, 203, 203)):
        report = f'data/post_settle_{tag}.txt'
        open(report, 'w').write('POST-SETTLEMENT VERDICT\nend of report\n')
        open(f'data/post_settle_{tag}.done', 'w').write('now\n')
        meta = dict(cohort=f'{tag}T12:00:00Z',
                    n_resolved=n_res, n_open=n_open)
        if final is not None:
            meta['final'] = final
        json.dump(meta, open(f'data/post_settle_{tag}.done.json', 'w'))
    rows = {r['cohort']: r for r in bs.load_batches()}
    assert rows['2026-10-15T12:00:00Z']['marker_terminal'] is False
    assert rows['2026-10-16T12:00:00Z']['marker_terminal'] is True
    assert rows['2026-10-17T12:00:00Z']['marker_terminal'] is False
    assert rows['2026-10-18T12:00:00Z']['marker_terminal'] is False


def test_final_gate_rejects_nonterminal_marker():
    rows = [dict(cohort=f'x{i}', accept='6/6', c1_verdict='MARKET BETTER',
                 c1_t=0.0, coverage_pct=100.0, batch_delta=10.0,
                 marker_terminal=False) for i in range(6)]
    ok, why = bs.final_gate(rows)
    assert not ok and 'non-terminal' in why, (ok, why)


def test_conclusion_ready_rejects_nonterminal_marker():
    rows = [row(chr(ord('a') + i)) for i in range(4)]
    rows[-1]['marker_terminal'] = False
    ok, why = bs.conclusion_ready(rows)
    assert not ok and 'non-terminal' in why, (ok, why)


def test_parse_report_ignores_in_chain_acceptance():
    text = '''$ python3 scripts/verdict_check.py --in-chain --cohort X --report X
  [ok  ] 1 done & tail     skipped in-chain
ACCEPTED (6/6 acceptance nodes)
$ python3 scripts/verdict_check.py --cohort X
  [FAIL] 1 done & tail     missing
NOT ACCEPTED (1 failing node(s))
end of report
'''
    assert bs.parse_report(text).get('accept') == 'no'


def test_parse_report_uses_explicit_final_acceptance():
    text = '''$ python3 scripts/verdict_check.py --in-chain --cohort X --report X
ACCEPTED (6/6 acceptance nodes)
FINAL ACCEPTANCE: NOT ACCEPTED (1 failing node(s))
end of report
'''
    assert bs.parse_report(text).get('accept') == 'no'


def test_parse_report_accepts_last_post_hoc_acceptance_without_dollar_boundary():
    text = '''$ python3 scripts/verdict_check.py --in-chain --cohort X --report X
ACCEPTED (6/6 acceptance nodes)
(in-chain self-check: node 1 runs post-hoc on the .done marker)
ACCEPTED (6/6 acceptance nodes)
end of report
'''
    assert bs.parse_report(text).get('accept') == '6/6'


def test_parse_report_rejects_lone_in_chain_acceptance():
    text = '''$ python3 scripts/verdict_check.py --in-chain --cohort X --report X
  [ok  ] 1 done & tail     skipped in-chain
ACCEPTED (6/6 acceptance nodes)
end of report
'''
    assert bs.parse_report(text).get('accept') == 'no'


def test_gates_reject_duplicate_cohorts():
    rows = [row(chr(ord('a') + i)) for i in range(4)]
    rows[-1]['cohort'] = rows[0]['cohort']
    assert bs.duplicate_cohorts(rows) == [rows[0]['cohort']]
    ok, why = bs.conclusion_ready(rows)
    assert not ok and 'duplicate cohort' in why, (ok, why)

    six = [dict(cohort=f'x{i}', accept='6/6', c1_verdict='MARKET BETTER',
                c1_t=0.0, coverage_pct=100.0, batch_delta=10.0)
           for i in range(6)]
    six[-1]['cohort'] = six[0]['cohort']
    ok, why = bs.final_gate(six)
    assert not ok and 'duplicate cohort' in why, (ok, why)


def test_main_json_preserves_marker_coverage(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.makedirs('data')
    tag = '2026-10-15'
    txt = f'data/post_settle_{tag}.txt'
    open(txt, 'w').write('POST-SETTLEMENT VERDICT\nend of report\n')
    open(txt[:-4] + '.done', 'w').write('now\n')
    json.dump(dict(cohort=tag + 'T12:00:00Z', final=False,
                   n_resolved=167, n_open=186),
              open(txt[:-4] + '.done.json', 'w'))
    monkeypatch.setattr(bs, 'cohort_batch_pnl', lambda _c: (1.0, 0.0))
    monkeypatch.setattr(bs, 'cohort_coverage', lambda _c: (186, 186))
    monkeypatch.setattr(bs, 'live_cumulative', lambda _c, _a: 0.0)
    monkeypatch.setattr(sys, 'argv', ['batch_summary.py', '--json',
                                     'data/summary.json'])
    bs.main()
    row = json.load(open('data/summary.json'))['batches'][0]
    assert row['coverage_resolved'] == 167 and row['coverage_total'] == 186, row
