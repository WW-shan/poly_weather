#!/usr/bin/env python3
"""Read-only fill/position comparison: live ledger vs paper state.

This does not pretend that live fills must equal paper fills.  It classifies
the economic differences so an operator can see whether the live orders are
behaving like the shared quote plan:

* matched live/paper fills at the same condition+leg within a time window;
* price or size mismatches on matched fills;
* live-only and paper-only fills;
* current open-position differences in shares.

Strict mode exits non-zero on any price mismatch or position difference.  After
the first real fills, this is the fill-level half of paper/live parity.  Quote
plan parity remains the separate preview audit.
"""
import argparse
import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import live_ledger as ll
import pmlib


def load_live_fills(ledger_path, since=None):
    ledger = ll.LiveLedger(ledger_path, repair=False)
    out = []
    for event in ledger.events('fill_confirmed'):
        data = event.get('data') or {}
        ts = float(data.get('matched_at') or event.get('ts') or 0.0)
        if since is not None and ts < float(since) - 1e-6:
            continue
        out.append(dict(
            ts=ts,
            cond=str(data.get('condition_id') or '').lower(),
            leg=str(data.get('outcome') or '').lower(),
            asset=str(data.get('asset_id') or ''),
            price=float(data.get('price') or 0.0),
            size=float(data.get('size') or 0.0),
            trade_id=data.get('trade_id'),
            side=str(data.get('side') or '').upper(),
        ))
    return out


def load_paper_fills(state_dir, since=None):
    path = os.path.join(state_dir, 'events.jsonl')
    if not os.path.exists(path):
        raise ValueError(f'paper events file missing: {path}')
    out = []
    for _lineno, event in pmlib.iter_jsonl(path, strict=True,
                                            require_object=True):
        ev = event.get('ev')
        if ev not in ('fill', 'flatten'):
            continue
        ts = float(event.get('print_ts') or event.get('ts') or 0.0)
        if since is not None and ts < float(since) - 1e-6:
            continue
        # In shadow.py, a maker fill is always a BUY of the quoted leg.  The
        # event's ``side`` is the incoming print side (a SELL print fills our
        # BUY quote), so comparing it directly with the live account-trade side
        # would reject every valid maker match.  Flatten events are our SELLs.
        side = 'SELL' if ev == 'flatten' else 'BUY'
        out.append(dict(
            ts=ts,
            cond=str(event.get('cond') or '').lower(),
            leg=str(event.get('leg') or '').lower(),
            asset=str(event.get('asset') or ''),
            price=float(event.get('price') or 0.0),
            size=float(event.get('size') or 0.0),
            trade_id=None,
            side=side,
        ))
    return out


def paper_positions(state_dir):
    state = pmlib.load_json_strict(os.path.join(state_dir, 'state.json'))
    out = {}
    for cond, pos in (state.get('positions') or {}).items():
        for leg in ('yes', 'no'):
            size = float(pos.get(leg) or 0.0)
            if size > 1e-9:
                out[(str(cond).lower(), leg)] = size
    return out


def load_paper_realized(state_dir, since=None):
    """Paper merge/settle/sell cash P&L since ``since`` from its event log."""
    path = os.path.join(state_dir, 'events.jsonl')
    if not os.path.exists(path):
        raise ValueError(f'paper events file missing: {path}')
    total = 0.0
    for _lineno, event in pmlib.iter_jsonl(path, strict=True,
                                            require_object=True):
        ev = event.get('ev')
        if ev not in ('merge', 'settle', 'sell', 'flatten'):
            continue
        ts = float(event.get('ts') or event.get('print_ts') or 0.0)
        if since is not None and ts < float(since) - 1e-6:
            continue
        if ev == 'merge':
            total += float(event.get('gain') or 0.0)
        else:
            total += (float(event.get('pnl') or 0.0)
                      - float(event.get('fee') or event.get('fee_estimate') or 0.0))
    return total


def load_paper_cash_delta(state_dir, since=None):
    """Paper cash-flow delta since ``since`` (buys negative, payouts positive).

    Paper's ``state.cash`` is cumulative from its own start.  A live process
    can start later, so its collateral delta must be compared with the paper
    cash flow over the same interval, not with paper's absolute cash balance.
    """
    path = os.path.join(state_dir, 'events.jsonl')
    if not os.path.exists(path):
        raise ValueError(f'paper events file missing: {path}')
    total = 0.0
    for _lineno, event in pmlib.iter_jsonl(path, strict=True,
                                            require_object=True):
        ev = event.get('ev')
        if ev not in ('fill', 'merge', 'settle', 'sell', 'flatten'):
            continue
        ts = float(event.get('print_ts') or event.get('ts') or 0.0)
        if since is not None and ts < float(since) - 1e-6:
            continue
        if ev == 'fill':
            total -= float(event.get('size') or 0.0) * float(
                event.get('price') or 0.0)
        elif ev == 'merge':
            total += float(event.get('size') or 0.0)
        elif ev == 'settle':
            # Real paper settle rows carry the gross payout.  Legacy/synthetic
            # rows may only carry P&L; use it as a conservative fallback rather
            # than silently treating the settlement as zero cash.
            if 'payout' in event:
                total += float(event.get('payout') or 0.0)
            else:
                total += float(event.get('pnl') or 0.0)
        else:
            total += float(event.get('size') or 0.0) * float(
                event.get('price') or 0.0)
    return total


def live_positions(ledger_path):
    ledger = ll.LiveLedger(ledger_path, repair=False)
    event = ledger.latest('position_snapshot')
    if not event:
        return {}, None
    out = collections.defaultdict(float)
    for row in (event.get('data') or {}).get('positions') or ():
        cond = str(row.get('condition_id') or '').lower()
        leg = str(row.get('outcome') or '').lower()
        size = float(row.get('size') or 0.0)
        if cond and leg in ('yes', 'no') and size > 1e-9:
            out[(cond, leg)] += size
    return dict(out), event.get('ts')


def realized_summary(ledger_path, since=None):
    ledger = ll.LiveLedger(ledger_path, repair=False)
    def keep(event):
        if since is None:
            return True
        try:
            return float(event.get('ts') or 0.0) >= float(since) - 1e-6
        except (TypeError, ValueError, OverflowError):
            return False

    settlements = [event for event in ledger.events('settlement')
                   if keep(event)]
    merges = [event for event in ledger.events('merge_confirmed')
              if keep(event)]
    sells = [event for event in ledger.events('sell_realized')
             if keep(event)]
    latest_settlements = {}
    for event in settlements:
        data = event.get('data') or {}
        latest_settlements[str(data.get('condition_id')
                               or event.get('event_id'))] = event
    merge_extras = [((e.get('data') or {}).get('extra') or {})
                    for e in merges]
    actual_pnls = [float(extra.get('actual_pnl') or 0)
                   for extra in merge_extras if 'actual_pnl' in extra]
    return dict(
        settlement_count=len(latest_settlements),
        settled_pnl=sum(float((e.get('data') or {}).get('pnl') or 0)
                        for e in latest_settlements.values()),
        merge_count=len(merges),
        merge_actual_count=len(actual_pnls),
        merge_actual_pnl=sum(actual_pnls),
        merge_pnl=sum(float(extra.get('actual_pnl',
                                      extra.get('expected_pnl')) or 0)
                      for extra in merge_extras),
        merge_estimated_pnl=sum(float(
            ((e.get('data') or {}).get('extra') or {}).get('expected_pnl') or 0)
            for e in merges),
        sell_count=len(sells),
        sell_realized_pnl=sum(float((e.get('data') or {}).get('pnl') or 0)
                              for e in sells),
        sell_fee_estimate=sum(float((e.get('data') or {}).get('fee_estimate') or 0)
                              for e in sells),
    )


def cash_balance_snapshot(ledger_path):
    """Return pUSD balance movement from the first to latest wallet snapshot.

    Paper's ``cash`` is a cash-flow ledger starting at zero; live collateral is
    an absolute pUSD balance.  Comparing the *change* in live collateral with
    paper cash is the meaningful parity check and catches missing merge/redeem
    or fee accounting even when both sides have different starting balances.
    """
    ledger = ll.LiveLedger(ledger_path, repair=False)
    rows = []
    for event in ledger.events('position_snapshot'):
        value = (event.get('data') or {}).get('collateral_usd')
        if value is None:
            continue
        try:
            value = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        rows.append((event.get('ts'), value))
    if not rows:
        return dict(initial=None, latest=None, delta=None,
                    initial_ts=None, latest_ts=None)
    initial_ts, initial = rows[0]
    latest_ts, latest = rows[-1]
    return dict(initial=initial, latest=latest, delta=latest - initial,
                initial_ts=initial_ts, latest_ts=latest_ts)


def match_fills(live_fills, paper_fills, window_s=300.0,
                price_tol=0.005, size_tol=0.01):
    candidates = []
    for i, live in enumerate(live_fills):
        for j, paper in enumerate(paper_fills):
            if live['cond'] != paper['cond'] or live['leg'] != paper['leg']:
                continue
            if live['side'] != paper['side']:
                continue
            dt = abs(live['ts'] - paper['ts'])
            if dt > window_s + 1e-9:
                continue
            candidates.append((dt, abs(live['price'] - paper['price']), i, j))
    candidates.sort()
    seen_live, seen_paper = set(), set()
    matches, price_bad, size_bad = [], [], []
    for dt, price_delta, i, j in candidates:
        if i in seen_live or j in seen_paper:
            continue
        seen_live.add(i); seen_paper.add(j)
        live, paper = live_fills[i], paper_fills[j]
        row = dict(live_trade_id=live.get('trade_id'),
                   condition_id=live['cond'], leg=live['leg'],
                   live_ts=live['ts'], paper_ts=paper['ts'],
                   dt=dt, live_price=live['price'],
                   paper_price=paper['price'],
                   live_size=live['size'], paper_size=paper['size'])
        if abs(live['price'] - paper['price']) > price_tol + 1e-12:
            price_bad.append(row)
        if abs(live['size'] - paper['size']) > size_tol + 1e-12:
            size_bad.append(row)
        matches.append(row)
    return dict(
        matched=matches,
        live_only=[live_fills[i] for i in range(len(live_fills))
                   if i not in seen_live],
        paper_only=[paper_fills[j] for j in range(len(paper_fills))
                    if j not in seen_paper],
        price_mismatch=price_bad,
        size_mismatch=size_bad,
    )


def compare(ledger_path, state_dir, since=None, window_s=300.0,
            price_tol=0.005, size_tol=0.01, cash_tol=0.01):
    ledger = ll.LiveLedger(ledger_path, repair=False)
    if since is None:
        since = ledger.first_ts()
    live = load_live_fills(ledger_path, since=since)
    paper = load_paper_fills(state_dir, since=since)
    fills = match_fills(live, paper, window_s=window_s,
                        price_tol=price_tol, size_tol=size_tol)
    lp, snapshot_ts = live_positions(ledger_path)
    pp = paper_positions(state_dir)
    paper_state = pmlib.load_json_strict(os.path.join(state_dir, 'state.json'))
    diffs = []
    for key in sorted(set(lp) | set(pp)):
        delta = lp.get(key, 0.0) - pp.get(key, 0.0)
        if abs(delta) > 1e-6:
            diffs.append(dict(condition_id=key[0], leg=key[1],
                              live=lp.get(key, 0.0), paper=pp.get(key, 0.0),
                              delta=delta))
    live_realized = realized_summary(ledger_path, since=since)
    live_balance = cash_balance_snapshot(ledger_path)
    paper_realized_since = load_paper_realized(state_dir, since=since)
    paper_cash_delta = load_paper_cash_delta(state_dir, since=since)
    paper_realized = dict(
        realized=float(paper_state.get('realized') or 0),
        realized_since=paper_realized_since,
        cash=float(paper_state.get('cash') or 0),
        equity_mark=float(paper_state.get('eq_mkt') or 0))
    live_cash = (live_realized['settled_pnl'] + live_realized['merge_pnl']
                 + live_realized['sell_realized_pnl']
                 - live_realized['sell_fee_estimate'])
    cash_diff = live_cash - paper_realized_since
    cash_parity = dict(live=live_cash, paper=paper_realized_since,
                       diff=cash_diff, tol=float(cash_tol),
                       ok=abs(cash_diff) <= float(cash_tol) + 1e-12)
    balance_diff = (None if live_balance['delta'] is None
                    else live_balance['delta'] - paper_cash_delta)
    cash_balance_parity = dict(
        live_initial=live_balance['initial'],
        live_latest=live_balance['latest'],
        live_delta=live_balance['delta'],
        paper_cash=paper_realized['cash'],
        paper_cash_delta=paper_cash_delta,
        diff=balance_diff,
        tol=float(cash_tol),
        ok=(None if balance_diff is None
            else abs(balance_diff) <= float(cash_tol) + 1e-12))
    return dict(
        ledger=ledger_path,
        paper_state_dir=state_dir,
        since=since,
        counts=dict(live_fills=len(live), paper_fills=len(paper),
                    matched=len(fills['matched']),
                    live_only=len(fills['live_only']),
                    paper_only=len(fills['paper_only']),
                    price_mismatch=len(fills['price_mismatch']),
                    size_mismatch=len(fills['size_mismatch']),
                    position_diff=len(diffs)),
        live_only=fills['live_only'][:200],
        paper_only=fills['paper_only'][:200],
        price_mismatch=fills['price_mismatch'][:200],
        size_mismatch=fills['size_mismatch'][:200],
        matched=fills['matched'][:200],
        live_snapshot_ts=snapshot_ts,
        position_diff=diffs[:200],
        live_realized=live_realized,
        live_cash_balance=live_balance,
        paper_realized=paper_realized,
        cash_parity=cash_parity,
        cash_balance_parity=cash_balance_parity,
        strict_ok=(not fills['price_mismatch']
                   and not fills['size_mismatch'] and not diffs),
    )


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--ledger', required=True)
    ap.add_argument('--state-dir', required=True)
    ap.add_argument('--since', type=float, default=None)
    ap.add_argument('--window-seconds', type=float, default=300.0)
    ap.add_argument('--price-tol', type=float, default=0.005)
    ap.add_argument('--size-tol', type=float, default=0.01)
    ap.add_argument('--cash-tol', type=float, default=0.01)
    ap.add_argument('--strict', action='store_true')
    ap.add_argument('--strict-cash', action='store_true')
    ap.add_argument('--json-out')
    args = ap.parse_args(argv)
    result = compare(args.ledger, args.state_dir, since=args.since,
                     window_s=args.window_seconds, price_tol=args.price_tol,
                     size_tol=args.size_tol, cash_tol=args.cash_tol)
    text = json.dumps(result, indent=1, default=str)
    if args.json_out:
        pmlib.atomic_write_json(args.json_out, result)
    print(text)
    ok = (result['strict_ok'] or not args.strict)
    if args.strict_cash:
        cash_ok = result['cash_parity'].get('ok') is True
        balance_ok = result['cash_balance_parity'].get('ok') is True
        ok = bool(ok and cash_ok and balance_ok)
    return 0 if ok else 2


if __name__ == '__main__':
    raise SystemExit(main())
