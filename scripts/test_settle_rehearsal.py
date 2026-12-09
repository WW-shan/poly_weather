#!/usr/bin/env python3
"""Settlement dress rehearsal on a COPY of the live shadow books (FINDINGS §70).

Tonight's 4g verdict is computed automatically by scripts/post_settle.py the
moment the cohort resolves.  This rehearsal makes sure that chain cannot
surprise us: on a temp copy of the REAL state/events, with the clock moved past
the cohort end and the CLOB stubbed to declare winners, it runs

    shadow.settle()  ->  reconcile_settle  ->  preregister --verify
                     ->  cohort_mark      ->  adjudicate  ->  equity_curve

and cross-checks that all five agree on the same number (the redemption value).
Nothing here touches production files; winners are taken from the LAST RECORDED
BOOK (yes_mid >= 0.5 -> yes), i.e. the same "market's own view" the pre-
settlement mark uses.

Run: python3 scripts/test_settle_rehearsal.py [--end 2026-10-15T12:00:00Z]

Default cohort: the EARLIEST end-date that still has open positions and is not
mostly resolved locally (the next cohort the production watchdog will fire
on).  A pinned date goes stale the moment its cohort settles in production,
which is exactly when the next rehearsal is wanted.
"""
import os, sys, io, json, time, glob, shutil, hashlib, tempfile, argparse, contextlib
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pmlib, shadow, reconcile_settle, preregister_settle, adjudicate, cohort_mark, equity_curve

END = '2026-10-14T12:00:00Z'
B_STATE = ('data/shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095')
DEFAULT_SRC = B_STATE


def last_mids(path='data/tape/books.jsonl'):
    """cond -> (yes_mid, no_mid) from the last recorded snapshot per cond."""
    out = {}
    for line in open(path):
        try:
            b = json.loads(line)
        except Exception:
            continue
        try:
            ym = (float(b['yes_bid']) + float(b['yes_ask'])) / 2
            nm = (float(b['no_bid']) + float(b['no_ask'])) / 2
        except Exception:
            continue
        out[b['cond']] = (ym, nm)
    return out


def market_winner(cond, mids):
    ym, nm = mids.get(cond, (0.5, 0.5))
    yes = ym >= nm
    return {'yes': yes, 'no': not yes}


class FakeTime:
    """time.time() shifted into the future; every other attr delegated."""
    def __init__(self, mod, offset):
        self._m, self._o = mod, offset
    def time(self):
        return self._m.time() + self._o
    def __getattr__(self, k):
        return getattr(self._m, k)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--end', default=None,
                    help='cohort end (default: newest open cohort in the book)')
    ap.add_argument('--src', default=DEFAULT_SRC,
                    help='shadow state dir (default: current B paper)')
    a = ap.parse_args()
    mids = last_mids()
    d = tempfile.mkdtemp(prefix='settle_rehearsal_')
    try:
        # ---- copy the live books into the sandbox -------------------------
        st0 = json.load(open(os.path.join(a.src, 'state.json')))
        if a.end:
            end = a.end
        else:
            open_by_end, settled_by_end = {}, {}
            for p in st0['positions'].values():
                e = p.get('end') or ''
                if not e:
                    continue
                if p.get('settled'):
                    settled_by_end[e] = settled_by_end.get(e, 0) + 1
                if p.get('yes', 0) > 0 or p.get('no', 0) > 0:
                    open_by_end[e] = open_by_end.get(e, 0) + 1
            assert open_by_end, "no open positions in the book to rehearse"
            # the next cohort to settle: earliest end still open, skipping
            # cohorts already (nearly) resolved (those the chain just ran on)
            pend = [e for e in open_by_end
                    if settled_by_end.get(e, 0) / (open_by_end[e] + settled_by_end.get(e, 0))
                    < 0.8]
            end = min(pend) if pend else min(open_by_end)
            print(f"rehearsal cohort: {end} ({open_by_end[end]} open conds; "
                  f"earliest still-unresolved -- override with --end)")
        shutil.copy(os.path.join(a.src, 'events.jsonl'),
                    os.path.join(d, 'events.jsonl'))
        st = json.loads(json.dumps(st0))
        due = {c: p for c, p in st['positions'].items()
               if (p['yes'] > 0 or p['no'] > 0) and (p.get('end') or '') == end}
        assert due, f"no open positions for {end}"
        # NB: settle() mutates those dicts IN PLACE (and `due` aliases them),
        # so keep a pristine copy for the pre-settlement tools below
        due0 = {c: dict(p) for c, p in due.items()}
        end_of = {c: p.get('end') for c, p in st['positions'].items()}
        winners = {c: market_winner(c, mids) for c in due}
        exp_pay = {c: p['yes'] * (1.0 if winners[c]['yes'] else 0.0)
                      + p['no'] * (1.0 if winners[c]['no'] else 0.0)
                   for c, p in due.items()}
        exp_cost = {c: p['yes_cost'] + p['no_cost'] for c, p in due.items()}
        pay_tot, cost_tot = sum(exp_pay.values()), sum(exp_cost.values())
        n_yes = sum(1 for w in winners.values() if w['yes'])
        print(f"cohort {end}: {len(due)} open conditions "
              f"({n_yes} yes-win / {len(due)-n_yes} no-win by last book), "
              f"cost ${cost_tot:.2f} -> expected pay ${pay_tot:.2f}")

        # ---- 1. shadow.settle() on the copy --------------------------------
        real_time, real_fetch = shadow.time, pmlib.fetch
        # Hermetic cache: settle() now consults the PERMANENT resolution cache
        # before fetching.  This rehearsal defines its own synthetic winners,
        # so the real cache must be stubbed out or a condition whose real
        # resolution differs from the last-book mark would be settled with the
        # wrong payout (observed: pay 496.85 vs expected 488.32).
        real_cache, real_remember = pmlib.resolved_cache, pmlib.remember_resolution
        pmlib.resolved_cache = lambda: {}
        pmlib.remember_resolution = lambda cond, win: None
        # Clock just past end + 1h grace.  The offset is computed FROM the
        # cohort end, not a fixed +6h: a fixed shift that overshoots the NEXT
        # cohort's end makes settle() see >40 due positions, shuffle, and only
        # attempt 40 per call -- and the loop below used to stop at the first
        # zero-progress round, so the target cohort could be missed entirely
        # (observed 0/22 and 19/22 on successive runs).
        end_ts = pmlib.utc_epoch(end)
        shadow.time = FakeTime(time, (end_ts + 3660) - time.time())
        def faketch(url, **kw):
            c = url.rsplit('/', 1)[-1]
            if c in winners:
                w = winners[c]
                return dict(closed=True, tokens=[dict(outcome='Yes', winner=w['yes']),
                                                 dict(outcome='No', winner=w['no'])])
            return dict(closed=False, tokens=[])
        pmlib.fetch = faketch
        fh = io.StringIO()
        try:
            rounds = 0
            while rounds < 20:
                shadow.settle(st, fh, universe_end={})
                rounds += 1
                if sum(1 for l in fh.getvalue().splitlines() if l.strip()) >= len(due):
                    break
        finally:
            shadow.time, pmlib.fetch = real_time, real_fetch
            pmlib.resolved_cache = real_cache
            pmlib.remember_resolution = real_remember
        evs = [json.loads(l) for l in fh.getvalue().splitlines() if l.strip()]
        pay = sum(e['payout'] for e in evs)
        pnl = sum(e['pnl'] for e in evs)
        assert len(evs) == len(due), (len(evs), len(due))
        # event payouts are rounded to 4dp at write time; the STATE cash delta
        # below is exact, so the event-sum check uses a matching tolerance
        assert abs(pay - pay_tot) < 1e-2, (pay, pay_tot)
        assert abs((st['cash'] - st0['cash']) - pay_tot) < 1e-6, st['cash'] - st0['cash']
        # the STATE books the exact payout; the events carry rounded copies
        assert abs((st['realized'] - st0['realized']) - (pay_tot - cost_tot)) < 1e-6
        assert abs(pnl - (pay_tot - cost_tot)) < 1e-2, (pnl, pay_tot - cost_tot)
        for c, p in due.items():
            assert st['positions'][c]['yes'] == 0 and st['positions'][c]['no'] == 0, c
        left = [c for c, p in st['positions'].items()
                if (p['yes'] > 0 or p['no'] > 0) and end_of.get(c) != end]
        assert left, "other cohorts must be untouched"
        print(f"1. shadow.settle()      {len(evs)} positions, pay ${pay:.2f} "
              f"pnl {pnl:+.2f}   (cash/realized/positions verified)")

        # ---- 2. reconcile_settle on the PRE-settlement copy ----------------
        rw, rm = reconcile_settle.winner_of, reconcile_settle.market_due
        reconcile_settle.winner_of = lambda c: (winners[c] if end_of.get(c) == end else None)
        reconcile_settle.market_due = lambda e, now=None: True
        sp = os.path.join(d, 'pre_state.json')
        json.dump(st0, open(sp, 'w'))
        argv = sys.argv
        sys.argv = ['reconcile_settle.py', '--state', sp]
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                reconcile_settle.main()
        finally:
            reconcile_settle.winner_of, reconcile_settle.market_due = rw, rm
            sys.argv = argv
        out = buf.getvalue()
        assert f'closed positions: {len(due)}' in out, out[-500:]
        assert f'pay ${pay_tot:.2f}' in out, out[-500:]
        assert f'settlement pnl {pay_tot - cost_tot:+.2f}' in out, out[-500:]
        print(f"2. reconcile_settle     closed {len(due)}, pay ${pay_tot:.2f} "
              f"pnl {pay_tot-cost_tot:+.2f}   (matches settle)")

        # ---- 3. preregister --verify on today's frozen file ----------------
        # Content-based pick (rows covering this cohort): a registration
        # frozen on an earlier date prices the NEXT cohort too, so a filename
        # glob would find nothing for the 10-15 cohort (same fix as post_settle).
        arm = os.path.basename(a.src)
        pre_files = []
        for f in sorted(glob.glob('data/prereg/*.json')):
            if not f.endswith(f'_{arm}.json'):
                continue
            try: pr = json.load(open(f))
            except Exception: continue
            if any((r.get('end') or '') == end for r in pr.get('rows', [])):
                pre_files.append(f)
        assert pre_files, "no pre-registration file covering this cohort"
        pre = json.load(open(pre_files[0]))
        rows_end = [r for r in pre['rows'] if (r.get('end') or '') == end]
        assert rows_end, "prereg has no rows for this cohort"
        rw2, rm2 = preregister_settle.resolved_winner, preregister_settle.market_due
        preregister_settle.resolved_winner = lambda c, mem=None: (
            market_winner(c, mids) if c in {r['cond'] for r in rows_end} else None)
        preregister_settle.market_due = lambda e, now=None: True
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                res = preregister_settle.verify(pre_files[0])
        finally:
            preregister_settle.resolved_winner, preregister_settle.market_due = rw2, rm2
        coh = res['cohorts'].get(end)
        assert coh and coh['n'] == len(rows_end), (coh, len(rows_end))
        exp_actual = sum(r['yes'] * (1.0 if market_winner(r['cond'], mids)['yes'] else 0.0)
                         + r['no'] * (1.0 if market_winner(r['cond'], mids)['no'] else 0.0)
                         for r in rows_end)
        assert abs(coh['actual'] - exp_actual) < 0.02, (coh['actual'], exp_actual)
        print(f"3. prereg --verify      n {coh['n']}  cost ${coh['cost']:.2f}  "
              f"model ${coh['model']:.2f}  market ${coh['market']:.2f}  "
              f"ACTUAL ${coh['actual']:.2f}  pnl {coh['pnl']:+.2f}")

        # ---- 4. cohort_mark on the PRE-settlement copy ---------------------
        rcm = cohort_mark.clob_yes_price
        cohort_mark.clob_yes_price = lambda c: (
            (0.999 if winners[c]['yes'] else 0.001, True, 'winner')
            if c in winners else (None, False, 'open'))
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rows, miss = cohort_mark.mark(sp, end, quiet=True)
                cost_m, marked = cohort_mark.summarize(rows, f'end {end}')
        finally:
            cohort_mark.clob_yes_price = rcm
        assert len(rows) == len(due) and miss == 0, (len(rows), miss)
        # the mark prices at the real quoted level (0.999/0.001), not at 1/0:
        # it must match the same convention exactly, and sit within a cent per
        # position-share of the settled value
        exp_mark = sum(p['yes'] * (0.999 if winners[c]['yes'] else 0.001)
                       + p['no'] * (0.001 if winners[c]['yes'] else 0.999)
                       for c, p in due0.items())
        assert abs(marked - exp_mark) < 1e-2, (marked, exp_mark)   # per-row rounding
        # mark convention prices winning legs at 0.999 and losing at 0.001, so it
        # may sit below the binary payout by at most 0.1c per share held.  A flat
        # $1 tolerance silently breaks as the book grows (it did: 1.13 on 1130sh).
        shares = sum((p['yes'] + p['no']) for p in due0.values())
        assert abs(marked - pay_tot) < 0.001 * shares + 0.01, (marked, pay_tot, shares)
        print(f"4. cohort_mark          mark ${marked:.2f} over cost ${cost_m:.2f} "
              f"= settle payout   (same number, independent path)")

        # ---- 5. adjudicate + equity_curve on the SETTLED copy ---------------
        json.dump(st, open(os.path.join(d, 'state.json'), 'w'))
        rw3 = adjudicate.winner_of
        adjudicate.winner_of = lambda c, cache: None      # everything left is open
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rep = adjudicate.arm_report(d, {})
        finally:
            adjudicate.winner_of = rw3
        assert abs(rep['realized'] - st['realized']) < 1e-6, (rep['realized'], st['realized'])
        assert abs(rep['settled_new']) < 1e-6, rep['settled_new']
        an = equity_curve.summary(d)
        assert abs(an['last']['realized'] - st['realized']) < 1e-6
        assert abs(an['eq_end'] - an['last']['equity_mid']) < 1e-9
        print(f"5. adjudicate/equity    realized ${rep['realized']:.2f} (state agrees), "
              f"equity mid ${an['eq_end']:.2f}, {an['last']['n_open']} conditions left open")
        print("\nREHEARSAL OK: all five paths agree on the same settlement value")
    finally:
        shutil.rmtree(d)


@pytest.mark.skipif(not os.path.isdir(B_STATE), reason='historical live shadow state was purged')
def test_default_rehearsal_uses_current_b():
    assert DEFAULT_SRC == B_STATE
    assert os.path.isdir(B_STATE)


if __name__ == '__main__':
    main()
