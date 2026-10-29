#!/usr/bin/env python3
"""Pre-register the settlement prediction for the OPEN inventory (FINDINGS §64).

Rationale: after a market resolves it is tempting to explain the outcome.  This
tool freezes, BEFORE resolution, what each arm's open inventory is expected to
redeem for -- under our weather model and under the market price -- so tomorrow's
reconciliation is a test, not a story.

  python3 scripts/preregister_settle.py                      # write (both arms)
  python3 scripts/preregister_settle.py --state data/shadow --no-write
  python3 scripts/preregister_settle.py --verify data/prereg/prereg_2026-10-14.json

Written file: data/prereg/prereg_<UTC date>.json
  {ts, arm, state, state_sha1, cycle, realized, cash,
   totals: {cost, model_expected, market_expected, n_positions, n_no_model},
   by_end: {...}, rows: [{cond, bucket, end, yes, no, cost, p_yes, mid, ...}]}

`--verify` re-reads it once markets are resolved and prints, per end-date cohort:
cost, model-expected payout, market-expected payout, ACTUAL payout, plus the
Brier score of our p_yes against the realised winner.
"""
import os, sys, json, glob, time, math, hashlib, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pmlib import (fetch, resolved_winner, market_due, utc_epoch,
                   load_json_strict, loads_strict, iter_jsonl,
                   atomic_write_json)


def clob_yes(cond):
    """Live CLOB view of the YES token (cached by pmlib.fetch).

    Needed because the recorded book stops updating the moment a market drops
    out of the universe -- for a cohort that is about to resolve, the snapshot is
    stale exactly when it matters most (measured: the 10-14 cohort flipped from
    -$73 on snapshots to +$12 on live prices)."""
    try:
        d = fetch(f"https://clob.polymarket.com/markets/{cond}", force=False)
    except Exception:
        return None
    if not isinstance(d, dict):
        return None
    for t in (d.get('tokens') or []):
        if str(t.get('outcome', '')).lower() == 'yes':
            if t.get('price') is not None:
                return float(t['price'])
            if 'winner' in t:
                return 1.0 if t['winner'] else 0.0
    return None

PREREG_DIR = 'data/prereg'
B_STATE = ('data/shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095/'
           'state.json')
DEFAULT_STATES = ['data/shadow/state.json', 'data/shadow_vg/state.json',
                  B_STATE]


def load_pyes(conds=None):
    """cond -> (p_yes, source file).  The weather layer stops pricing an event
    once its observation day starts, so the newest probs file may not cover a
    position we still hold: walk the archived files newest -> oldest and take
    each condition's LAST view (still strictly before resolution)."""
    fs = sorted(glob.glob('data/weather/probs_*.json'))
    out, files = {}, []
    for f in reversed(fs):
        try:
            d = load_json_strict(f)
            if not isinstance(d, dict) or not isinstance(d.get('rows'), list):
                raise ValueError('not an object with a rows list')
        except Exception as exc:
            raise ValueError(f'weather probability cache unreadable {f}: '
                             f'{type(exc).__name__}: {exc}') from exc
        files.append(os.path.basename(f))
        for r in d.get('rows', []):
            c = r['cond']
            if c in out:
                continue
            if conds is not None and c not in conds:
                continue
            out[c] = (float(r['p_yes']), os.path.basename(f))
        if conds is not None and len(out) >= len(conds):
            break
    return out, files


def load_fill_pyes(state_path):
    """cond -> q_pyes of the LAST fill (the model's view when we quoted that leg).
    Only fills booked after the q_pyes instrumentation carry it."""
    out = {}
    ep = os.path.join(os.path.dirname(state_path), 'events.jsonl')
    if not os.path.exists(ep):
        return out
    for _lineno, e in iter_jsonl(ep, strict=True, require_object=True):
        if e.get('ev') == 'fill' and e.get('q_pyes') is not None:
            out[e['cond']] = float(e['q_pyes'])
    return out


def snapshot(state_path, use_clob=False, quiet=False):
    raw = open(state_path, 'rb').read()
    st = loads_strict(raw.decode('utf-8'))
    if not isinstance(st, dict) or not isinstance(st.get('positions') or {}, dict):
        raise ValueError(f'{state_path}: invalid state structure')
    books = st.get('_books_last') or {}
    conds = {c for c, p in st.get('positions', {}).items() if p['yes'] + p['no'] > 0}
    pys, py_files = load_pyes(conds)
    fill_pys = load_fill_pyes(state_path)
    rows = []
    for cond, p in st.get('positions', {}).items():
        size = p['yes'] + p['no']
        if size <= 0:
            continue
        b = books.get(cond) or {}
        if not isinstance(b, dict) or b.get('empty') is True:
            b = {}
        mid = None
        if b.get('yes_bid') is not None and b.get('yes_ask') is not None:
            mid = (float(b['yes_bid']) + float(b['yes_ask'])) / 2
        py, py_src = pys.get(cond, (None, None))
        if py is None and cond in fill_pys:
            py, py_src = fill_pys[cond], 'fill-time' 
        pc = clob_yes(cond) if use_clob else None
        if use_clob and not quiet:
            print('.', end='', flush=True)
        rows.append(dict(cond=cond, bucket=b.get('slug', '') or cond[:14], end=p.get('end'),
                         yes=round(p['yes'], 4), no=round(p['no'], 4),
                         cost=round(p['yes_cost'] + p['no_cost'], 4),
                         p_yes=py, p_yes_src=py_src, mid=mid,
                         p_clob=pc,
                         clob_expected=(None if pc is None else
                                        round(p['yes'] * pc + p['no'] * (1 - pc), 4)),
                         model_expected=(None if py is None else
                                         round(p['yes'] * py + p['no'] * (1 - py), 4)),
                         market_expected=(None if mid is None else
                                          round(p['yes'] * mid + p['no'] * (1 - mid), 4))))
    def agg(rs):
        known = [r for r in rs if r['model_expected'] is not None]
        mk = [r for r in rs if r['market_expected'] is not None]
        ck = [r for r in rs if r.get('clob_expected') is not None]
        return dict(n=len(rs), n_no_model=len(rs) - len(known), n_no_market=len(rs) - len(mk),
                    cost=round(sum(r['cost'] for r in rs), 2),
                    model_expected=round(sum(r['model_expected'] for r in known), 2),
                    market_expected=round(sum(r['market_expected'] for r in mk), 2),
                    clob_expected=(round(sum(r['clob_expected'] for r in ck), 2) if ck else None),
                    n_clob=len(ck))
    by_end = {}
    for r in rows:
        by_end.setdefault(r['end'] or 'unknown', []).append(r)
    return dict(ts=int(time.time()), time=time.strftime('%Y-%m-%d %H:%M:%S'),
                state=state_path, state_sha1=hashlib.sha1(raw).hexdigest(),
                cycle=st.get('cycle'), realized=round(st.get('realized', 0.0), 2),
                cash=round(st.get('cash', 0.0), 2), probs_files=py_files,
                totals=agg(rows), by_end={k: agg(v) for k, v in sorted(by_end.items())},
                rows=sorted(rows, key=lambda r: -r['cost']))


def show(snap, label=''):
    t = snap['totals']
    print(f"  {snap['state']:<18} {label}cycle {snap['cycle']}  positions {t['n']}  "
          f"cost ${t['cost']:.2f}  realized ${snap['realized']:.2f}")
    if t.get('clob_expected') is not None:
        print(f"    CURRENT CLOB mark ${t['clob_expected']:.2f} (n={t['n_clob']})")
    print(f"    expected payout: model ${t['model_expected']:.2f}"
          + (f"  (no model for {t['n_no_model']})" if t['n_no_model'] else '')
          + f"   market ${t['market_expected']:.2f}"
          + (f"  (no book for {t['n_no_market']})" if t['n_no_market'] else ''))
    for end, a in snap['by_end'].items():
        cl = (f"  clob ${a['clob_expected']:7.2f}" if a.get('clob_expected') is not None else "")
        print(f"      end {end:<22} n {a['n']:3d}  cost ${a['cost']:7.2f}  "
              f"model ${a['model_expected']:7.2f}  market ${a['market_expected']:7.2f}{cl}")


def write(snap, tag=None):
    os.makedirs(PREREG_DIR, exist_ok=True)
    day = time.strftime('%Y-%m-%d', time.gmtime())
    arm = (os.path.basename(snap['state'].split('/')[0]) + '_' +
           os.path.basename(os.path.dirname(snap['state']))) \
        if snap['state'].startswith('data/') else 'arm'
    name = f"prereg_{day}_{arm}.json" if not tag else f"prereg_{day}_{tag}_{arm}.json"
    path = os.path.join(PREREG_DIR, name)
    if os.path.exists(path):
        print(f"  refusing to overwrite {path} (pre-registrations must be immutable)")
        return path
    tmp = path + '.tmp'
    atomic_write_json(tmp, snap)
    os.replace(tmp, path)
    print(f"  wrote {path}  (state sha1 {snap['state_sha1'][:12]})")
    return path


def verify(path):
    pre = load_json_strict(path)
    if not isinstance(pre, dict) or not isinstance(pre.get('rows'), list):
        raise ValueError(f'{path}: invalid pre-registration structure')
    print(f"pre-registration {path}")
    print(f"  frozen {pre['time']}  state sha1 {pre['state_sha1'][:12]}  "
          f"cycle {pre['cycle']}")
    # A row is a PRE-registration only for cohorts that were still OPEN when
    # this file was frozen.  A row whose end date had already passed at freeze
    # time (e.g. the 10-15 rows of a freeze made after the 10-15 close, or
    # leftover rows of an older, already-closed cohort) carries a forecast that
    # could observe the weather -- scoring it as a prediction would inflate the
    # model's apparent skill.  The full snapshot stays in the file for audit;
    # only the scoring here drops such rows.
    frozen_ts = pre.get('ts', 0)
    kept, stale = [], 0
    for r in pre['rows']:
        end = r.get('end') or ''
        end_ts = utc_epoch(end)
        if end_ts is not None and frozen_ts and end_ts <= frozen_ts:
            stale += 1
            continue
        kept.append(r)
    if stale:
        print(f"  post-close rows excluded: {stale} (cohort had already ended "
              f"when this file was frozen)")
    pre['rows'] = kept
    mem = {}
    now = time.time()
    got = {}
    for r in pre['rows']:
        if not market_due(r['end'], now):
            continue
        w = resolved_winner(r['cond'], mem)
        if w is None:
            continue
        got[r['cond']] = 1.0 if w['yes'] else 0.0
    print(f"  resolved {len(got)}/{len(pre['rows'])} positions "
          f"({len({r['cond'] for r in pre['rows']})} conditions)")
    coh = {}
    for r in pre['rows']:
        coh.setdefault(r['end'] or 'unknown', []).append(r)
    out = {}
    for end, rs in sorted(coh.items()):
        res = [r for r in rs if r['cond'] in got]
        if not res:
            continue
        cost = sum(r['cost'] for r in res)
        actual = sum(r['yes'] * got[r['cond']] + r['no'] * (1 - got[r['cond']]) for r in res)
        mexp = sum(r['model_expected'] for r in res if r['model_expected'] is not None)
        kexp = sum(r['market_expected'] for r in res if r['market_expected'] is not None)
        out[end] = dict(n=len(res), cost=round(cost, 2), model=round(mexp, 2),
                        market=round(kexp, 2), actual=round(actual, 2),
                        pnl=round(actual - cost, 2))
        print(f"  end {end:<22} n {len(res):3d}  cost ${cost:7.2f}  "
              f"model ${mexp:7.2f}  market ${kexp:7.2f}  ACTUAL ${actual:7.2f}"
              f"   (pnl {actual - cost:+7.2f})")
    # Brier over distinct conditions where we had a model probability
    seen, se, n = {}, 0.0, 0
    # and the decisive form of 64.3 criterion 1: model vs market on the SAME
    # resolved rows.  Each row froze its own p_yes (model) AND mid (market) at
    # the same instant, so the pairing needs no tape matching/tolerance -- the
    # historical edge_ledger version matched snapshots to books within 1h.
    pn, pse_m, pse_k, dsum, dsum2 = 0, 0.0, 0.0, 0.0, 0.0
    for r in pre['rows']:
        if r['cond'] not in got or r['p_yes'] is None or r['cond'] in seen:
            continue
        seen[r['cond']] = 1
        y = got[r['cond']]
        se += (r['p_yes'] - y) ** 2
        n += 1
        if r.get('mid') is not None:
            dm = (r['p_yes'] - y) ** 2 - (r['mid'] - y) ** 2
            pse_m += (r['p_yes'] - y) ** 2
            pse_k += (r['mid'] - y) ** 2
            dsum += dm
            dsum2 += dm * dm
            pn += 1
    if n:
        print(f"  Brier on our positions' conditions: {se/n:.4f}  (n={n})")
    paired = None
    if pn:
        mean_d = dsum / pn                       # model - market, >0 => market better
        sd = math.sqrt(max(dsum2 / pn - mean_d * mean_d, 0.0) * pn / (pn - 1)) \
            if pn > 1 else None
        t = mean_d / (sd / math.sqrt(pn)) if sd else None
        direction = 'MARKET better' if mean_d > 0 else 'MODEL better'
        if t is None:
            verdict = f'{direction} (n<2, no t)'
        elif abs(t) < 2:
            verdict = f'{direction} but insignificant (|t|<2)'
        else:
            verdict = direction.upper()
        print(f"  paired Brier (same resolved rows): model {pse_m/pn:.4f} vs market "
              f"{pse_k/pn:.4f}  n={pn}  diff(model-market) {mean_d:+.4f}"
              + (f"  t={t:+.2f}" if t is not None else "")
              + f"  -> {verdict}")
        paired = dict(n=pn, model=pse_m / pn, market=pse_k / pn,
                      diff=mean_d, t=t, verdict=verdict)
    return dict(resolved=len(got), cohorts=out,
                brier=(se / n if n else None), n_brier=n, paired=paired)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state', nargs='+', default=list(DEFAULT_STATES))
    ap.add_argument('--no-write', action='store_true')
    ap.add_argument('--clob', action='store_true',
                    help='also fetch the CURRENT CLOB price per position (cached); '
                         'the last recorded book is stale once a market drops out '
                         'of the universe')
    ap.add_argument('--tag', default=None, help='suffix for a SECOND registration the '
                    'same day (e.g. --tag 2100Z); the plain date file is never overwritten')
    ap.add_argument('--verify', default=None)
    a = ap.parse_args()
    if a.verify:
        verify(a.verify)
        return
    for sp in a.state:
        if not os.path.exists(sp):
            print("  missing", sp)
            continue
        snap = snapshot(sp, use_clob=a.clob, quiet=a.no_write)
        show(snap)
        if not a.no_write:
            write(snap, a.tag)


if __name__ == '__main__':
    main()
