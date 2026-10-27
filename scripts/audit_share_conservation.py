#!/usr/bin/env python3
"""Audit per-condition YES/NO share conservation from activity JSONL.

This is deliberately independent of the P&L code.  It reconstructs token
shares from cash-flow activity and fails closed when an event cannot be
attributed:

  TRADE BUY      +size on the traded leg
  TRADE SELL     -size on the traded leg
  SPLIT          +size on both legs
  MERGE          -size on both legs
  REDEEM         -size on the redeemed leg
  CONVERSION     unresolved unless the caller supplies decoded legs

Cash-only rows (rebates, rewards, deposits, withdrawals, yield, tips) do not
change shares.  A MERGE or REDEEM that makes a leg negative is a hard error;
it usually means the window is missing an opening position or an activity row.

Usage:
  python3 scripts/audit_share_conservation.py \
    --activity data/activity_windows/2026-10-20_24h.jsonl \
    --json-out /tmp/share_audit.json

For a complete wallet history, also pass --positions so the rebuilt residual
shares must match the wallet's current positions.
"""
import argparse
import collections
import json
import math
import os


TOL = 1e-6
CASH_ONLY = {
    'MAKER_REBATE', 'TAKER_REBATE', 'REWARD', 'REFERRAL_REWARD',
    'DEPOSIT', 'WITHDRAWAL', 'YIELD', 'TIP',
}
SHARE_TYPES = {'TRADE', 'SPLIT', 'MERGE', 'REDEEM', 'CONVERSION'}


def _f(value, default=None):
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return out if math.isfinite(out) else default


def _leg(row):
    idx = row.get('outcomeIndex')
    if idx in (0, '0'):
        return 'yes'
    if idx in (1, '1'):
        return 'no'
    outcome = str(row.get('outcome') or '').strip().lower()
    return outcome if outcome in ('yes', 'no') else None


def _cond(row):
    return str(row.get('conditionId') or row.get('condition_id') or '').lower()


def _key(row):
    return (
        row.get('transactionHash') or row.get('transaction_hash'),
        row.get('timestamp'), row.get('type'), row.get('asset'),
        row.get('size'), row.get('price'), _cond(row),
        row.get('side'), row.get('outcomeIndex'),
    )


def load_rows(paths):
    """Load activity JSONL, dedupe identical rows, and reject bad lines."""
    rows, seen, bad = [], set(), []
    for path in paths:
        if not os.path.exists(path):
            raise FileNotFoundError(path)
        with open(path, encoding='utf-8') as fh:
            for lineno, raw in enumerate(fh, 1):
                if not raw.strip():
                    continue
                try:
                    row = json.loads(raw)
                except Exception as exc:
                    bad.append((path, lineno, type(exc).__name__))
                    continue
                if not isinstance(row, dict):
                    bad.append((path, lineno, 'not_object'))
                    continue
                key = _key(row)
                if key in seen:
                    continue
                seen.add(key)
                rows.append(row)
    rows.sort(key=lambda r: (_f(r.get('timestamp'), float('inf')),
                             str(_key(r))))
    return rows, bad


def empty_state():
    return collections.defaultdict(lambda: {'yes': 0.0, 'no': 0.0})


def add_opening(state, opening):
    for cond, legs in (opening or {}).items():
        for leg in ('yes', 'no'):
            state[str(cond).lower()][leg] += float((legs or {}).get(leg) or 0.0)


def replay(rows, opening=None, tol=TOL):
    """Return state, violations, unresolved conditions, unsupported types."""
    state = empty_state()
    add_opening(state, opening)
    violations = []
    unresolved = set()
    unsupported = collections.Counter()
    counts = collections.Counter()

    def apply(cond, leg, delta, row, label):
        state[cond][leg] += delta
        if state[cond][leg] < -tol:
            violations.append(dict(
                kind='negative_shares', cond=cond, leg=leg,
                shares=state[cond][leg], label=label,
                tx=row.get('transactionHash') or row.get('transaction_hash'),
                ts=row.get('timestamp')))

    for row in rows:
        typ = str(row.get('type') or '').upper()
        if typ in CASH_ONLY:
            counts[typ] += 1
            continue
        if typ not in SHARE_TYPES:
            unsupported[typ or '<empty>'] += 1
            continue
        cond = _cond(row)
        if not cond:
            unsupported[typ + ':missing_condition'] += 1
            continue
        size = _f(row.get('size'))
        if size is None or size < 0:
            unsupported[typ + ':bad_size'] += 1
            continue
        counts[typ] += 1

        if typ == 'TRADE':
            leg = _leg(row)
            side = str(row.get('side') or '').upper()
            if leg is None:
                unsupported['TRADE:missing_leg'] += 1
                continue
            if side not in ('BUY', 'SELL'):
                unsupported['TRADE:bad_side'] += 1
                continue
            apply(cond, leg, size if side == 'BUY' else -size, row, side)
        elif typ == 'SPLIT':
            apply(cond, 'yes', size, row, 'SPLIT')
            apply(cond, 'no', size, row, 'SPLIT')
        elif typ == 'MERGE':
            apply(cond, 'yes', -size, row, 'MERGE')
            apply(cond, 'no', -size, row, 'MERGE')
        elif typ == 'REDEEM':
            leg = _leg(row)
            if leg is None:
                unsupported['REDEEM:missing_leg'] += 1
                continue
            apply(cond, leg, -size, row, 'REDEEM')
        elif typ == 'CONVERSION':
            unresolved.add(cond)

    return state, violations, unresolved, unsupported, counts


def load_positions(path):
    """Load a positions JSONL/JSON into ``{condition: {yes, no}}``.

    Accepts the data-api fields (conditionId/outcomeIndex/current_size) and
    the SDK fields (condition_id/outcome/size).  Rows without a condition id
    or a leg are rejected rather than silently skipped.
    """
    if not path:
        return {}
    raw = open(path, encoding='utf-8').read()
    if path.endswith('.json'):
        doc = json.loads(raw)
        if isinstance(doc, dict) and isinstance(doc.get('positions'), list):
            rows = doc['positions']
        elif isinstance(doc, list):
            rows = doc
        elif isinstance(doc, dict):
            rows = []
            for cond, legs in doc.items():
                for leg in ('yes', 'no'):
                    if isinstance(legs, dict) and leg in legs:
                        rows.append(dict(conditionId=cond, outcome=leg,
                                         size=legs[leg]))
        else:
            raise ValueError(f'{path}: unsupported positions root')
    else:
        rows = []
        for lineno, line in enumerate(raw.splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except Exception as exc:
                raise ValueError(f'{path}:{lineno}: bad JSON: {exc}') from exc
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{lineno}: row is not an object')
            rows.append(row)

    out = empty_state()
    for row in rows:
        cond = _cond(row)
        leg = _leg(row)
        if not cond or leg is None:
            raise ValueError(f'{path}: position lacks condition/leg: {row!r}')
        size = _f(row.get('current_size', row.get('size')))
        if size is None or size < 0:
            raise ValueError(f'{path}: invalid position size: {row!r}')
        out[cond][leg] += size
    return dict(out)


def compare_positions(computed, expected, skip=(), tol=TOL):
    mismatches = []
    skip = {str(c).lower() for c in skip}
    conds = set(computed) | set(expected)
    for cond in sorted(conds):
        if cond in skip:
            continue
        for leg in ('yes', 'no'):
            got = float(computed.get(cond, {}).get(leg, 0.0))
            want = float(expected.get(cond, {}).get(leg, 0.0))
            if abs(got - want) > tol:
                mismatches.append(dict(cond=cond, leg=leg, rebuilt=got,
                                       wallet=want, delta=got - want))
    return mismatches


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--activity', action='append', required=True,
                    help='activity JSONL; repeat for multiple files')
    ap.add_argument('--opening', default=None,
                    help='opening positions JSONL/JSON (required for a window)')
    ap.add_argument('--positions', default=None,
                    help='current positions JSONL/JSON to reconcile')
    ap.add_argument('--json-out', default=None)
    ap.add_argument('--tol', type=float, default=TOL)
    ap.add_argument('--allow-unresolved', action='store_true',
                    help='do not fail solely because CONVERSION is present')
    a = ap.parse_args()

    rows, bad = load_rows(a.activity)
    opening = load_positions(a.opening) if a.opening else {}
    state, violations, unresolved, unsupported, counts = replay(
        rows, opening=opening, tol=a.tol)
    expected = load_positions(a.positions) if a.positions else None
    mismatches = (compare_positions(state, expected, skip=unresolved,
                                    tol=a.tol) if expected is not None else [])

    print(f'rows={len(rows):,} bad={len(bad)} types={dict(counts)}')
    print(f'conditions={len(state):,} unresolved_conversions={len(unresolved):,} '
          f'negative_violations={len(violations):,} '
          f'unsupported={sum(unsupported.values()):,}')
    if bad:
        print('bad lines:', bad[:10])
    if violations:
        print('first negative violations:')
        for v in violations[:10]:
            print(' ', v)
    if unsupported:
        print('unsupported:', dict(unsupported))
    if mismatches:
        print(f'position mismatches={len(mismatches):,}; first:')
        for m in mismatches[:10]:
            print(' ', m)
    elif expected is not None:
        print('position reconciliation: exact within tolerance')

    ok = (not bad and not violations and not unsupported and not mismatches
          and (a.allow_unresolved or not unresolved))
    if a.json_out:
        payload = dict(
            activity=a.activity, rows=len(rows), bad=bad,
            counts=dict(counts), conditions=len(state),
            violations=violations[:100], violations_total=len(violations),
            unresolved=sorted(unresolved), unsupported=dict(unsupported),
            mismatches=mismatches[:100], mismatches_total=len(mismatches),
            ok=ok,
        )
        with open(a.json_out, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, indent=1)
        print('->', a.json_out)
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
