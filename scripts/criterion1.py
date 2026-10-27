#!/usr/bin/env python3
"""Criterion 1, batch form: does OUR frozen model beat the MARKET on the same
rows?  (FINDINGS §64.3, 判据 1)

The per-file `preregister_settle.py --verify` line gives the paired Brier for
each registration file; this tool pools the files correctly:

  * only PRE-CLOSE freezes count (a file frozen after the cohort closed could
    see the weather and is excluded, §77.1);
  * the two arms hold the same markets, so each row would appear twice -- units
    are deduped by (freeze instant, condition), and the tool verifies the arms
    really do carry identical p_yes/mid for a shared condition;
  * each freeze instant is a SEPARATE information set, and the same condition
    is a separate unit per instant (frozen at 27.6h vs 28.4h before close are
    different predictions, not repeats), so instants are pooled with their own
    within-instant variance accounted for in the t-stat.

Output: per-instant breakdown + the pooled paired Brier and t-stat; the same
numbers land in the post_settle report automatically.

  python3 scripts/criterion1.py --cohort 2026-10-15T12:00:00Z
"""
import os, sys, json, glob, math, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pmlib import resolved_winner, market_due, utc_epoch, load_json_strict

PREREG_DIR = 'data/prereg'


def parse_end(iso):
    parsed = utc_epoch(iso)
    if parsed is None:
        raise ValueError(f'invalid UTC end timestamp: {iso!r}')
    return parsed


FREEZE_TOL = 300              # the two arms freeze seconds apart, not hours


def cluster_freezes(tss, tol=FREEZE_TOL):
    """{ts: representative} -- adjacent freezes within `tol` seconds collapse
    into one information set (the ARM pairs land ~1-2s apart; genuinely
    different freezes are hours apart).  Fixed-width buckets fail here: a 2s
    gap can straddle a bucket boundary (real case: 16:24:59 vs 16:25:01)."""
    out, reps = {}, []
    for ts in sorted(tss):
        if reps and ts - reps[-1] <= tol:
            out[ts] = reps[-1]
        else:
            reps.append(ts)
            out[ts] = ts
    return out


def select_files(cohort, prereg_dir=PREREG_DIR):
    """Pre-close registration files carrying rows for this cohort."""
    end_ts = parse_end(cohort)
    out = []
    for f in sorted(glob.glob(os.path.join(prereg_dir, '*.json'))):
        try:
            pre = load_json_strict(f)
            if not isinstance(pre, dict) or not isinstance(pre.get('rows'), list):
                raise ValueError('not an object with a rows list')
        except Exception as exc:
            raise ValueError(f'pre-registration unreadable {f}: '
                             f'{type(exc).__name__}: {exc}') from exc
        ts = pre.get('ts', 0)
        if not ts or ts >= end_ts:
            continue                      # post-close freeze: not scoreable
        rows = [r for r in pre.get('rows', []) if (r.get('end') or '') == cohort]
        if rows:
            out.append((f, ts, rows))
    return out


def collect(cohort, prereg_dir=PREREG_DIR, verbose=True):
    """[(unit)] with unit = dict(ts, cond, arm, p, mid, y), deduped per
    (instant, cond); returns units + a list of arm-agreement notes."""
    files = select_files(cohort, prereg_dir)
    tsmap = cluster_freezes([ts for _f, ts, _r in files])
    mem, got = {}, {}
    for f, ts, rows in files:
        for r in rows:
            c = r['cond']
            if c in got:
                continue
            if not market_due(r['end'], time.time()):
                continue
            w = resolved_winner(c, mem)
            if w is not None:
                got[c] = 1.0 if w['yes'] else 0.0
    units, seen, notes = [], {}, []
    for f, ts, rows in files:
        for r in rows:
            c, y = r['cond'], got.get(r['cond'])
            if y is None or r.get('p_yes') is None or r.get('mid') is None:
                continue
            key = (tsmap[ts], c)
            u = dict(ts=ts, rep=tsmap[ts], cond=c, arm=os.path.basename(f),
                     p=r['p_yes'], mid=r['mid'], y=y)
            if key in seen:
                prev = seen[key]
                if abs(prev['p'] - u['p']) > 1e-9 or abs(prev['mid'] - u['mid']) > 1e-9:
                    notes.append(f"{c[:10]}: arms disagree at freeze {ts} "
                                 f"({prev['arm']} p={prev['p']:.4f}/mid={prev['mid']:.4f} "
                                 f"vs {u['arm']} p={u['p']:.4f}/mid={u['mid']:.4f})")
                continue
            seen[key] = u
            units.append(u)
    return units, notes


def stats(units):
    n = len(units)
    if not n:
        return None
    bm = sum((u['p'] - u['y']) ** 2 for u in units) / n
    bk = sum((u['mid'] - u['y']) ** 2 for u in units) / n
    ds = [(u['p'] - u['y']) ** 2 - (u['mid'] - u['y']) ** 2 for u in units]
    mean_d = sum(ds) / n
    if n > 1:
        var = (sum(d * d for d in ds) / n - mean_d * mean_d) * n / (n - 1)
        sd = math.sqrt(max(var, 0.0))
        t = mean_d / (sd / math.sqrt(n)) if sd else None
    else:
        t = None
    return dict(n=n, model=bm, market=bk, diff=mean_d, t=t)


def verdict_text(s):
    direction = 'MARKET better' if s['diff'] > 0 else 'MODEL better'
    if s['t'] is None:
        return f"{direction} (n<2, no t)"
    if abs(s['t']) < 2:
        return f"{direction} but insignificant (|t|<2)"
    return direction.upper()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cohort', required=True)
    ap.add_argument('--prereg-dir', default=PREREG_DIR)
    a = ap.parse_args()
    units, notes = collect(a.cohort, a.prereg_dir)
    files = select_files(a.cohort, a.prereg_dir)
    print(f"criterion 1: frozen model vs market, paired  cohort {a.cohort}")
    print(f"  pre-close registration file(s): {len(files)}")
    for nt in notes:
        print(f"  NOTE arms disagree: {nt}")
    if not units:
        print("  no resolved (model, market, outcome) units yet")
        return 1
    by_rep = {}
    for u in units:
        by_rep.setdefault(u['rep'], []).append(u)
    for _rep, us in sorted(by_rep.items()):
        ts = min(u['ts'] for u in us)
        s = stats(us)
        lead = (parse_end(a.cohort) - ts) / 3600.0
        local = time.strftime('%m-%d %H:%M', time.localtime(ts))
        print(f"  freeze {local} (lead {lead:.1f}h)  n={s['n']:>3}  "
              f"model {s['model']:.4f}  market {s['market']:.4f}  "
              f"diff(model-market) {s['diff']:+.4f}"
              + (f"  t={s['t']:+.2f}" if s['t'] is not None else "")
              + f"  -> {verdict_text(s)}")
    pooled = stats(units)
    print(f"  pooled  n={pooled['n']:>3}  model {pooled['model']:.4f}  "
          f"market {pooled['market']:.4f}  diff(model-market) {pooled['diff']:+.4f}"
          + (f"  t={pooled['t']:+.2f}" if pooled['t'] is not None else "")
          + f"  -> {verdict_text(pooled)}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
