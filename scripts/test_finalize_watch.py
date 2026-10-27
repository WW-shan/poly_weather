#!/usr/bin/env python3
"""Offline regression for finalize_watch (post-verdict draft composer).

Pins the pre-registered branch mechanics:
  * 'SYMMETRIC WINS' delta verdict -> 对称胜 branch; 'VALUE GATE' -> 门控胜;
  * missing delta_verdict falls back to the audited numbers, and a missing
    delta altogether yields the explicit 未定 marker (never a silent guess);
  * the composed draft carries the audited numbers verbatim and refuses to
    print ACCEPTED when the report says otherwise.

Run: python3 scripts/test_finalize_watch.py
"""
import os, sys, json, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import finalize_watch as fw


def main():
    r = dict(sym_realized=100.0, vg_realized=80.0, delta=20.0,
             delta_verdict='SYMMETRIC WINS (audit口径)',
             cap_sym_pct=12.0, cap_vg_pct=9.0, cap_verdict='SYMMETRIC WINS ON CAPITAL',
             c1_n=93, c1_model=0.21, c1_market=0.15, c1_diff=0.06, c1_t=2.5,
             c1_verdict='MARKET BETTER', accept='6/6', brier=0.06,
             dead_won_002=1, dead_n_002=100, locked_lost_002=0)
    # The report's adjudicate line is ERA-CUMULATIVE; the batch's own outcome
    # must come from the state-anchored cohort delta.  Regression: 10-18 had
    # delta_verdict='SYMMETRIC WINS' (cumulative) while the batch was VALUE
    # GATE +$189.85 -- the draft must follow the batch, not the cumulative line.
    key, text = fw.choose_branch(dict(r, batch_sym=-439.73, batch_vg=-384.73))
    assert key == 'vg', key
    print("choose_branch prefers batch delta over cumulative verdict : OK")

    key, text = fw.choose_branch(r)
    assert key == 'sym' and '对称胜分支' in text, (key, text[:50])
    print("choose_branch sym : OK")

    r2 = dict(r, delta_verdict='VALUE GATE WINS (audit口径)')
    key, text = fw.choose_branch(r2)
    assert key == 'vg' and '不翻案' in text, (key, text[:50])
    print("choose_branch vg  : OK")

    r3 = dict(r, sym_realized=5.0, vg_realized=9.0)
    r3.pop('delta_verdict')
    key, _ = fw.choose_branch(r3)  # numeric fallback: vg >= sym -> vg
    assert key == 'vg', key
    r4 = {k: v for k, v in r3.items() if k not in ('sym_realized', 'vg_realized')}
    key, text = fw.choose_branch(r4)
    assert key == 'unknown' and '人工判读' in text
    print("choose_branch fallback/unknown : OK")

    draft = fw.compose_draft('2026-10-16', 'data/post_settle_2026-10-16.txt', r,
                             dict(cohort='2026-10-16T12:00:00Z', n_resolved=180, n_open=23),
                             'CONCLUSION-READY: no -- batches 3/4', 'ACCEPTED (6/6 acceptance nodes)',
                             'cohort preview ...', '10-17 10:30:00')
    for needle in ('sym $100.0', 'vg $80.0', 'n=93', 'ACCEPTED (6/6', '对称胜分支',
                   '定论', 'CONCLUSION §2', 'FINAL 需 100%'):
        assert needle in draft, needle
    assert '+$20.0' in draft or '$20.0' in draft
    print("compose_draft numbers/branch : OK")

    r5 = dict(r, accept='5/6')
    d5 = fw.compose_draft('2026-10-16', 'x.txt', r5, {}, '', '', '', 'now')
    assert '**5/6**' in d5 and 'ACCEPTED (6/6' not in d5.split('## 1')[1].split('## 2')[0]
    print("compose_draft refuses fake ACCEPTED : OK")

    # A cohort with no event-log P&L is UNKNOWN, not a 0-vs-0 symmetric win.
    real_pnl, real_cov = fw.bs.cohort_batch_pnl, fw.bs.cohort_coverage
    fw.bs.cohort_batch_pnl = lambda _c: (0.0, 0.0)
    fw.bs.cohort_coverage = lambda _c: (1, 1)
    try:
        d0 = fw.compose_draft('2026-10-16', 'x.txt', r, {}, '', '', '', 'now')
    finally:
        fw.bs.cohort_batch_pnl, fw.bs.cohort_coverage = real_pnl, real_cov
    assert '本批 cohort Δbatch' not in d0, d0
    print("compose_draft: no-event batch is not 0-vs-0 : OK")

    st = fw.compose_status('10-17 04:30:00',
                           'completed batches: 2\nCONCLUSION-READY: no -- batches 2/4',
                           {'2026-10-16T12:00:00Z': dict(res=87, tot=203, pct=43, done=False),
                            '2026-10-15T12:00:00Z': dict(res=203, tot=203, pct=100, done=True)},
                           ['finalize_2026-10-15.md'], False, 'batches 2/4')
    for needle in ('CONCLUSION-READY: no', 'finalize_2026-10-15.md', '87/203 (43%)',
                   '[.done', '10-20', '资金/实盘'):
        assert needle in st, needle
    print("compose_status aggregate + calendar : OK")

    st2 = fw.compose_status('10-17 04:30:00', 'batch table',
                            {}, [], False, 'legacy A/B mixed',
                            True, 'symmetric-only selected')
    assert 'CONCLUSION-READY (LEGACY A/B): no' in st2, st2
    assert 'DEPLOYMENT-READY (SYMMETRIC-ONLY): **YES**' in st2, st2
    print("compose_status keeps legacy A/B separate from B : OK")

    # A corrupt marker or a report without the terminal sentinel must not be
    # eligible for finalization.  This is the difference between "the pipeline
    # wrote a .done file" and "the report is complete and attributable".
    d = tempfile.mkdtemp(prefix='finalize_marker_test_')
    old = os.getcwd()
    try:
        os.chdir(d)
        os.makedirs('data')
        txt = 'data/post_settle_2026-10-16.txt'
        open(txt, 'w').write('report body\nend of report\n')
        open('data/post_settle_2026-10-16.done', 'w').write('x\n')
        open('data/post_settle_2026-10-16.done.json', 'w').write('{broken')
        assert fw.pending('2026-10-16') == [], 'corrupt marker was eligible'
        json.dump(dict(cohort='2026-10-16T12:00:00Z'),
                  open('data/post_settle_2026-10-16.done.json', 'w'))
        assert len(fw.pending('2026-10-16')) == 1
        json.dump(dict(cohort='2026-10-15T12:00:00Z'),
                  open('data/post_settle_2026-10-16.done.json', 'w'))
        assert fw.pending('2026-10-16') == [], 'wrong-cohort marker was eligible'
        json.dump(dict(cohort='2026-10-16T12:00:00Z'),
                  open('data/post_settle_2026-10-16.done.json', 'w'))
        open(txt, 'w').write('report body\n')
        assert fw.pending('2026-10-16') == [], 'truncated report was eligible'
    finally:
        os.chdir(old)
        shutil.rmtree(d)
    print("pending rejects corrupt marker/truncated report : OK")
    print("all finalize_watch tests green")


if __name__ == '__main__':
    main()
