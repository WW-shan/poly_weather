#!/usr/bin/env python3
"""C5: queue-fidelity time series + taker-size-calibrated fill probability.

queue_check.py (FINDINGS §62) gives two bounds: raw realized (count every print
at our price as a fill) and strict (drop every B_ fill).  This tool:
  1. buckets the same fill classes by UTC day -> is the B_ share shrinking or
     growing as the books get busier?
  2. estimates P(we are reached) for each B_ fill from the taker-size
     distribution of the SAME market/token on the recorded tape:
        surv = P(print_size > shares_ahead_of_us)
     and reports the calibrated realized as the linear interpolation
        strict + (raw - strict) * mean_surv
     (a stated approximation: fill->merge attribution is not linear).

Approximations, stated: taker sizes pooled per (cond, token) across both sides;
markets without local prints fall back to the pooled global distribution.

Run:
  python3 scripts/queue_survival.py                      # both arms
  python3 scripts/queue_survival.py --state-dir data/shadow_vg --json out.json
"""
import os, sys, json, argparse, datetime, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import queue_check as qc

TAPES = ('data/tape/gt.jsonl', 'data/tape/trades.jsonl')


def token_map():
    """(cond, leg) -> asset id, from the live universe + its history."""
    tok = {}
    for path in ('data/tape/universe_hist.jsonl', 'data/tape/universe.json'):
        if not os.path.exists(path):
            continue
        fh = open(path)
        for line in fh:
            try:
                d = json.loads(line)
            except Exception:
                continue
            rows = d.get('rows') if isinstance(d, dict) else d
            for r in rows or []:
                if not r.get('conditionId'):
                    continue
                if r.get('yes'):
                    tok[(r['conditionId'], 'yes')] = r['yes']
                if r.get('no'):
                    tok[(r['conditionId'], 'no')] = r['no']
        fh.close()
    return tok


def load_prints(conds):
    """(cond, asset) -> [taker sizes] for prints on the markets we filled."""
    per = {}
    for path in TAPES:
        if not os.path.exists(path):
            continue
        for line in open(path):
            try:
                d = json.loads(line)
            except Exception:
                continue
            c, a = d.get('cond'), d.get('asset')
            if c in conds and a:
                per.setdefault((c, a), []).append(float(d.get('size') or 0))
    return per


def survival_prob(sizes, ahead):
    """P(print_size > ahead).  None when we have no local sample."""
    if not sizes:
        return None
    hit = sum(1 for s in sizes if s > float(ahead) + 1e-9)
    return hit / len(sizes)


def calibrate(raw, strict, mean_surv):
    """Interpolate the two queue_check bounds by the mean survival of B_."""
    if mean_surv is None:
        return None
    return strict + (raw - strict) * mean_surv


def day_of(ts):
    return datetime.datetime.utcfromtimestamp(int(ts)).strftime('%Y-%m-%d')


def analyse(state_dir, max_stale=300.0, no_align=False):
    fills, events = qc.load_fills(state_dir)
    if not no_align:
        try:
            n_have = int(json.load(open(os.path.join(state_dir, 'state.json')))['fills_count'])
        except Exception:
            n_have = None
        if n_have and n_have < len(fills):
            fills = fills[-n_have:]
    idx = qc.load_books({f['cond'] for f in fills})
    tok = token_map()
    prints = load_prints({f['cond'] for f in fills})
    # pooled fallback: all taker sizes per leg
    pooled = {'yes': [], 'no': []}
    for (c, leg), asset in tok.items():
        sizes = prints.get((c, asset))
        if sizes:
            pooled.setdefault(leg, []).extend(sizes)
    per_day = {}
    detail = []
    survs = []
    for f in fills:
        k, ahead, method = qc.classify(f, idx, max_stale)
        d = day_of(f.get('print_ts') or f['ts'])
        row = per_day.setdefault(d, dict(fills=0, A=0, B=0, B_=0, C=0,
                                         survived=0.0, surv_n=0))
        row['fills'] += 1
        row[k] = row.get(k, 0) + 1
        if k == 'B_' and ahead is not None:
            asset = tok.get((f['cond'], f.get('leg')))
            sizes = prints.get((f['cond'], asset)) if asset else None
            p = survival_prob(sizes, ahead)
            if p is None:
                p = survival_prob(pooled.get(f.get('leg')) or [], ahead)
            if p is None:
                p = 0.5          # no sample anywhere: neutral prior
            row['survived'] += p
            row['surv_n'] += 1
            survs.append(p)
            detail.append(dict(cond=f['cond'], leg=f.get('leg'), ahead=ahead,
                               p=round(p, 3), size=float(f['size'])))
    real_all, merged_all = qc.replay(events, lambda e: True)
    classes = {}
    for f in fills:
        k, _a, _m = qc.classify(f, idx, max_stale)
        classes[id(f)] = k
    real_def, merged_def = qc.replay(
        [e for e in events if e.get('ev') != 'fill' or id(e) in classes],
        lambda e: classes.get(id(e), '?') in ('A', 'B'))
    mean_surv = statistics.mean(survs) if survs else None
    cal = calibrate(real_all, real_def, mean_surv)
    return dict(state_dir=state_dir, per_day=per_day, real_all=real_all,
                real_def=real_def, calibrated=cal, mean_surv=mean_surv,
                b_under_count=len(survs), detail=detail)


def print_report(r):
    print(f"\n=== {r['state_dir']}")
    print(f"{'日期(UTC)':<12}{'fills':>6}{'A':>5}{'B':>5}{'B_':>5}{'C':>5}"
          f"{'B_占比':>8}{'B_存活均值':>10}")
    for d in sorted(r['per_day']):
        row = r['per_day'][d]
        n = max(row['fills'], 1)
        surv = (row['survived'] / row['surv_n']) if row['surv_n'] else None
        print(f"{d:<12}{row['fills']:>6}{row['A']:>5}{row['B']:>5}{row['B_']:>5}"
              f"{row['C']:>5}{row['B_']/n:>8.1%}"
              f"{(f'{surv:.2f}' if surv is not None else '-'):>10}")
    ms = r['mean_surv']
    line = (f"realized raw ${r['real_all']:.2f} | strict(drop B_) ${r['real_def']:.2f}")
    if r['calibrated'] is not None:
        line += f" | calibrated ${r['calibrated']:.2f}"
    print(line)
    if ms is not None:
        print(f"B_ fills with survival estimate: {r['b_under_count']}, mean P(reached) = {ms:.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state-dir', action='append')
    ap.add_argument('--max-stale', type=float, default=300.0)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    arms = a.state_dir or ['data/shadow', 'data/shadow_vg']
    out = {}
    for arm in arms:
        if not os.path.exists(os.path.join(arm, 'events.jsonl')):
            print(f"skip {arm}: no events")
            continue
        r = analyse(arm, a.max_stale)
        print_report(r)
        out[arm] = r
    if a.json:
        json.dump(out, open(a.json, 'w'), indent=1)
        print(f"\n-> {a.json}")


if __name__ == '__main__':
    main()
