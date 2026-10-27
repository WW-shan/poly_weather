#!/usr/bin/env python3
"""Regression tests for the settlement pre-registration (FINDINGS §64).

A pre-registration is only worth anything if it is (a) frozen before the market
resolves, (b) immutable, and (c) reproducible from the stored snapshot.  Pinned
here: the aggregation math (model vs market expected payout), the "no model /
no book" accounting (never silently zero-filled), write-once semantics, and the
--verify comparison against a (stubbed) resolution.

Run: python3 scripts/test_preregister.py
"""
import os, sys, json, tempfile, shutil, io, contextlib
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import preregister_settle as ps


def mk_state(path, positions, books=None):
    json.dump(dict(cycle=7, realized=1.25, cash=-10.0, positions=positions,
                   _books_last=books or {}), open(path, 'w'))


def main():
    d = tempfile.mkdtemp(prefix='prereg_test_')
    real_prereg_dir = ps.PREREG_DIR
    try:
        assert ps.B_STATE in ps.DEFAULT_STATES
        assert ps.DEFAULT_STATES[0] == 'data/shadow/state.json'
        sp = os.path.join(d, 'state.json')
        mk_state(sp, {
            '0xA': dict(yes=10.0, no=0.0, yes_cost=4.0, no_cost=0.0, end='2026-10-14T12:00:00Z'),
            '0xB': dict(yes=0.0, no=8.0, yes_cost=0.0, no_cost=4.8, end='2026-10-14T12:00:00Z'),
            '0xC': dict(yes=5.0, no=0.0, yes_cost=2.5, no_cost=0.0, end='2026-10-15T12:00:00Z'),
            '0xD': dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0),      # ignored
        }, {'0xA': dict(yes_bid=0.40, yes_ask=0.44, slug='a'),
            '0xB': dict(yes_bid=0.40, yes_ask=0.44, slug='b')})
        ps.load_pyes = lambda conds=None: ({'0xA': (0.30, 'probs_x.json'),
                                            '0xC': (0.80, 'probs_x.json')}, ['probs_x.json'])
        ps.load_fill_pyes = lambda p: {}
        snap = ps.snapshot(sp)
        # a genuine pre-registration is frozen BEFORE the cohorts it prices:
        # pin the freeze clock ahead of both end dates (2026-10-13 04:00Z)
        snap['ts'] = 1791900000
        r = {x['cond']: x for x in snap['rows']}
        assert len(snap['rows']) == 3, snap['rows']                    # 0xD (flat) dropped
        assert abs(r['0xA']['model_expected'] - 3.0) < 1e-9            # 10 * 0.30
        assert abs(r['0xA']['market_expected'] - 4.2) < 1e-9           # mid 0.42
        assert r['0xB']['model_expected'] is None                      # no model -> None
        assert abs(r['0xB']['market_expected'] - 4.64) < 1e-9          # 8 * (1 - 0.42)
        assert r['0xC']['model_expected'] is not None
        t = snap['totals']
        assert t['n'] == 3 and t['n_no_model'] == 1, t
        assert abs(t['cost'] - 11.3) < 1e-9, t                         # 4 + 4.8 + 2.5
        assert abs(t['model_expected'] - (3.0 + 4.0)) < 1e-9, t        # 0xC: 5*0.8 = 4
        assert abs(t['market_expected'] - (4.2 + 4.64)) < 1e-9, t
        assert t['n_no_market'] == 1, t                                # 0xC has no book
        assert list(snap['by_end']) == ['2026-10-14T12:00:00Z', '2026-10-15T12:00:00Z']
        assert snap['rows'][0]['cond'] == '0xB', snap['rows']          # cost desc
        print("snapshot aggregation             : OK")

        ps.PREREG_DIR = os.path.join(d, 'prereg')
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            p1 = ps.write(snap)
        assert os.path.exists(p1)
        blob = open(p1).read()
        with contextlib.redirect_stdout(buf):
            p2 = ps.write(snap)
        assert p1 == p2 and open(p1).read() == blob, "pre-registration must be immutable"
        print("write-once (immutable)           : OK")

        # --verify with a stubbed resolution: the YES token wins 0xA and 0xB,
        # so the 0xA yes leg pays $10 and the 0xB no leg pays $0.
        ps.resolved_winner = lambda cond, mem=None: (
            {'yes': True, 'no': False} if cond in ('0xA', '0xB') else None)
        ps.market_due = lambda end, now=None, **kw: True
        with contextlib.redirect_stdout(buf):
            out = ps.verify(p1)
        coh = out['cohorts']['2026-10-14T12:00:00Z']
        # actual = 0xA 10*1 + 0xB 8*0 = 10 ; cost 8.8 ; model 3.0 ; market 8.84
        assert coh['n'] == 2 and abs(coh['actual'] - 10.0) < 1e-9, coh
        assert abs(coh['cost'] - 8.8) < 1e-9 and abs(coh['model'] - 3.0) < 1e-9, coh
        assert abs(coh['pnl'] - 1.2) < 1e-9, coh
        # Brier over the resolved conditions we had a model for: only 0xA -> 0.49
        assert out['n_brier'] == 1 and abs(out['brier'] - 0.49) < 1e-9, out
        # 64.3 criterion 1 paired form: 0xA has model 0.30 AND market mid 0.42
        # against a YES outcome -> model (0.30-1)^2=0.49 vs market (0.42-1)^2=0.3364
        pr = out['paired']
        assert pr and pr['n'] == 1, pr
        assert abs(pr['model'] - 0.49) < 1e-9 and abs(pr['market'] - 0.3364) < 1e-9, pr
        assert abs(pr['diff'] - 0.1536) < 1e-9 and pr['t'] is None, pr
        assert pr['verdict'].startswith('MARKET better'), pr
        assert '2026-10-15T12:00:00Z' not in out['cohorts']            # unresolved
        print("verify vs stubbed resolution     : OK")

        # a registration frozen AFTER a cohort closed must not score that
        # cohort (the forecast could see the weather); still-open cohorts in
        # the same file keep scoring.
        snap2 = json.loads(json.dumps(snap))
        snap2['ts'] = 1792000000        # after 10-14T12:00Z, before 10-15T12:00Z
        p3 = os.path.join(ps.PREREG_DIR, 'prereg_2026-10-15_late.json')
        json.dump(snap2, open(p3, 'w'))
        with contextlib.redirect_stdout(buf) as b2:
            out2 = ps.verify(p3)
        assert '2026-10-14T12:00:00Z' not in out2['cohorts'], out2['cohorts']
        assert 'post-close rows excluded: 2' in b2.getvalue(), b2.getvalue()
        print("post-close rows not scored       : OK")

        # paired form needs n>=2 for a t-stat (and must print one when it does):
        # add a second modelled row and check the sign convention end to end
        snap3 = json.loads(json.dumps(snap))
        snap3['rows'].append(dict(cond='0xE', bucket='e', end='2026-10-14T12:00:00Z',
                                  yes=1.0, no=0.0, cost=0.2, p_yes=0.90, mid=0.20,
                                  p_yes_src='probs_x.json', model_expected=0.9,
                                  market_expected=0.2))
        snap3['ts'] = 1791900000
        ps.resolved_winner = lambda cond, mem=None: (
            {'yes': True, 'no': False} if cond in ('0xA', '0xB', '0xE') else None)
        p4 = os.path.join(ps.PREREG_DIR, 'prereg_2026-10-13_paired.json')
        json.dump(snap3, open(p4, 'w'))
        with contextlib.redirect_stdout(io.StringIO()) as b4:
            out4 = ps.verify(p4)
        pr4 = out4['paired']
        assert pr4 and pr4['n'] == 2, (pr4, b4.getvalue())
        # 0xE: model (0.9-1)^2=0.01 vs market (0.2-1)^2=0.64 -> model better
        assert pr4['diff'] < 0 and pr4['t'] is not None and pr4['t'] < 0, pr4
        assert 't=' in b4.getvalue() and 'MODEL better' in b4.getvalue(), b4.getvalue()
        print("paired model-vs-market Brier     : OK")
    finally:
        ps.PREREG_DIR = real_prereg_dir
        shutil.rmtree(d)
    print("\nALL PRE-REGISTRATION TESTS PASSED")


if __name__ == '__main__':
    main()


def test_load_pyes_rejects_corrupt_cache(monkeypatch, tmp_path):
    path = tmp_path / 'probs_bad.json'
    path.write_text('{"rows": [], "rows": []}')
    monkeypatch.setattr(ps.glob, 'glob', lambda _pattern: [str(path)])
    with pytest.raises(ValueError):
        ps.load_pyes()


def test_verify_rejects_duplicate_json_keys(tmp_path):
    path = tmp_path / 'prereg.json'
    path.write_text('{"ts": 1, "rows": [], "rows": []}')
    with pytest.raises(ValueError):
        ps.verify(str(path))
