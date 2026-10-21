#!/usr/bin/env python3
"""Why a cohort is still open, and what the remaining buckets can do to Δbatch.

Replays the corrected ledger exactly like cohort_bounds.py (so the bounds match
the official tool), then annotates each still-open condition with Polymarket's
UMA proposal history and last outcome price.  The market-implied number is a
scenario estimate, NOT a verdict: only settlement decides the batch.

Run: python3 scripts/dispute_watch.py --cohort 2026-10-19T12:00:00Z
"""
import argparse, collections, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import repair_replay as rr
from cohort_preview import cond_end_map
from cohort_bounds import bounds
from pmlib import fetch

GAMMA = 'https://gamma-api.polymarket.com/markets?condition_ids='


def stage(statuses):
    """Human-readable UMA stage from Gamma's status history."""
    if not statuses:
        return 'no UMA proposal indexed'
    tail = statuses[-1]
    if tail == 'proposed':
        return ('re-proposed after dispute' if 'disputed' in statuses
                else 'proposal in liveness')
    if tail == 'disputed':
        return 'in UMA DVM'
    return str(tail)


def prices_of(market):
    p = (market or {}).get('outcomePrices')
    if isinstance(p, str):
        try:
            p = json.loads(p)
        except Exception:
            p = []
    try:
        return float(p[0]), float(p[1])
    except Exception:
        return None, None


def annotate(cond, row, market):
    """Attach question / UMA stage / last price and E[Δ] to one bounds row."""
    market = market or {}
    statuses = market.get('umaResolutionStatuses') or []
    if isinstance(statuses, str):
        try:
            statuses = json.loads(statuses)
        except Exception:
            statuses = []
    p_yes, p_no = prices_of(market)
    expected = None
    if p_yes is not None:
        expected = round(p_yes * row['yes_delta'] + p_no * row['no_delta'], 6)
    return dict(cond=cond, question=market.get('question') or '(unknown)',
                closed=bool(market.get('closed')),
                uma_status=market.get('umaResolutionStatus') or '-',
                statuses=statuses, stage=stage(statuses),
                p_yes=None if p_yes is None else round(p_yes, 4),
                yes_delta=row['yes_delta'], no_delta=row['no_delta'],
                expected_delta=expected)


def replay_and_bound(cohort, arms, prints):
    ends = cond_end_map()[0]
    replayed = {}
    for arm in arms:
        st = json.load(open(os.path.join(arm, 'state.json')))
        ev = [json.loads(l) for l in open(os.path.join(arm, 'events.jsonl')) if l.strip()]
        replayed[arm] = rr.replay(ev, rr.print_sizes(prints),
                                  since=int(st.get('started', 0) or 0), ends=ends)
    cur = (replayed[arms[0]]['cohort'].get(cohort, 0.0) -
           replayed[arms[1]]['cohort'].get(cohort, 0.0))
    lo, hi, rows = bounds({k: v['positions'] for k, v in replayed.items()},
                          ends, cohort, tuple(arms))
    return ends, round(cur, 6), lo, hi, rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cohort', required=True)
    ap.add_argument('--arms', nargs=2, default=['data/shadow', 'data/shadow_vg'])
    ap.add_argument('--prints', nargs='+',
                    default=['data/tape/gt.jsonl', 'data/tape/trades.jsonl'])
    ap.add_argument('--json', default=None)
    a = ap.parse_args()

    _ends, cur, lo, hi, rows = replay_and_bound(a.cohort, a.arms, a.prints)
    total_lo, total_hi = round(cur + lo, 2), round(cur + hi, 2)
    verdict = ('SYMMETRIC WINS IN ALL OUTCOMES' if total_lo > 0 else
               'VALUE GATE WINS IN ALL OUTCOMES' if total_hi < 0 else
               'UNRESOLVED (direction can flip)')
    annotated = []
    for row in rows:
        try:
            d = fetch(GAMMA + row['cond'], ttl=300)
            m = d[0] if isinstance(d, list) and d else {}
        except Exception:
            m = {}
        annotated.append(annotate(row['cond'], row, m))

    implied = [r['expected_delta'] for r in annotated if r['expected_delta'] is not None]
    implied_sum = round(sum(implied), 2) if implied else None
    implied_final = (round(cur + implied_sum, 2)
                     if implied_sum is not None and len(implied) == len(annotated)
                     else None)
    stages = collections.Counter(r['stage'] for r in annotated)

    print(f"cohort {a.cohort}")
    print(f"  corrected current Δbatch {cur:+.2f}; unresolved {len(rows)}")
    print(f"  unresolved contribution [{lo:+.2f}, {hi:+.2f}]")
    print(f"  total range [{total_lo:+.2f}, {total_hi:+.2f}] -> {verdict}")
    if implied_final is None:
        print(f"  market-implied final Δ: n/a (priced {len(implied)}/{len(annotated)})")
    else:
        print(f"  market-implied final Δ: {implied_final:+.2f} "
              f"(scenario estimate at last prices, NOT a verdict)")
    if stages:
        print("  UMA stages: " + ', '.join(f"{k} {v}" for k, v in stages.most_common()))
    print()
    print(f"{'condition':12} {'stage':28} {'pYES':>6} {'yesΔ':>7} {'noΔ':>7} {'E[Δ]':>7}  question")
    for r in annotated:
        py = f"{r['p_yes']:.3f}" if r['p_yes'] is not None else '  ?  '
        ed = f"{r['expected_delta']:+7.2f}" if r['expected_delta'] is not None else '   ?   '
        print(f"{r['cond'][:12]:12} {r['stage'][:28]:28} {py:>6} "
              f"{r['yes_delta']:+7.2f} {r['no_delta']:+7.2f} {ed}  {r['question']}")

    if a.json:
        out = dict(cohort=a.cohort, current_delta=round(cur, 2),
                   unresolved=len(rows), unresolved_lo=lo, unresolved_hi=hi,
                   total_lo=total_lo, total_hi=total_hi, verdict=verdict,
                   implied_delta=implied_sum, implied_final_delta=implied_final,
                   stages=dict(stages), rows=annotated)
        json.dump(out, open(a.json, 'w'), indent=1)


if __name__ == '__main__':
    main()
