#!/usr/bin/env python3
"""Audit replay settlement against original Gamma market evidence.

The replay audit proves that booked winners agree with the frozen cache and
that resolution times are causal.  This audit closes the remaining loop:
every condition with a fill must have a definite Gamma winner, and the cache,
closedTime sidecar, universe end date and replay settlement must all agree
with that Gamma row.
"""
import argparse
import datetime as dt
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import fetch_resolution_times as frt
import pair_shadow_replay as psr


def parse_array(value, field):
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(f'{field} is not JSON: {value!r}') from exc
        if isinstance(parsed, list):
            return parsed
    raise ValueError(f'{field} is not a JSON list: {value!r}')


def gamma_winner(market):
    """Return the definite yes/no winner encoded by Gamma, else None."""
    try:
        outcomes = parse_array(market.get('outcomes'), 'outcomes')
        prices = parse_array(market.get('outcome_prices'),
                             'outcome_prices')
    except ValueError:
        return None
    if len(outcomes) != 2 or len(prices) != 2:
        return None
    try:
        labeled = {str(label).strip().lower(): float(price)
                   for label, price in zip(outcomes, prices)}
    except (TypeError, ValueError):
        return None
    if set(labeled) != {'yes', 'no'}:
        return None
    yes, no = labeled['yes'], labeled['no']
    if yes >= 0.999 and no <= 0.001:
        return {'yes': True, 'no': False}
    if no >= 0.999 and yes <= 0.001:
        return {'yes': False, 'no': True}
    return None


def load_gamma_markets(path):
    with open(path, encoding='utf-8') as fh:
        data = json.load(fh)
    rows = data.get('markets') if isinstance(data, dict) else data
    if isinstance(rows, dict):
        iterable = rows.items()
    elif isinstance(rows, list):
        iterable = ((row.get('condition_id') or row.get('conditionId'), row)
                    for row in rows if isinstance(row, dict))
    else:
        raise ValueError('Gamma evidence must contain markets')
    out, duplicates = {}, []
    for key, row in iterable:
        cond = str(key or row.get('condition_id') or row.get('conditionId')
                   or '').strip().lower()
        if not cond:
            continue
        if cond in out:
            duplicates.append(cond)
            continue
        out[cond] = dict(row)
    return out, duplicates


def is_replay_payload(path):
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return False
    return (isinstance(data, dict) and isinstance(data.get('fills'), list)
            and isinstance(data.get('summary'), dict))


def load_replay_conditions(paths, include_settled=False):
    fill_conditions = set()
    settled_conditions = set()
    for path in paths:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
        for fill in data.get('fills') or []:
            cond = str(fill.get('cond') or '').strip().lower()
            if cond:
                fill_conditions.add(cond)
        if include_settled:
            settled_conditions.update(
                str(cond or '').strip().lower()
                for cond in (data.get('settled') or {}) if cond)
    return fill_conditions, settled_conditions


def load_end_dates(path):
    ends = {}
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            try:
                snapshot = json.loads(line)
            except json.JSONDecodeError:
                continue
            for row in snapshot.get('rows') or []:
                cond, end = row.get('conditionId'), row.get('end')
                if not cond or not end:
                    continue
                ts = frt.parse_closed_time(end)
                if ts is not None:
                    ends[str(cond).lower()] = ts
    return ends


def audit_conditions(conditions, gamma, cache, resolution_times, end_dates,
                     replay_settled=None, require_end=False):
    errors = []
    counts = {
        'conditions': len(conditions),
        'gamma_definite': 0,
        'cache_definite': 0,
        'resolution_times': 0,
        'gamma_cache_agree': 0,
        'gamma_time_agree': 0,
        'universe_end_agree': 0,
        'replay_settlements_checked': 0,
    }
    for cond in sorted(conditions):
        market = gamma.get(cond)
        if market is None:
            errors.append(f'missing Gamma market: {cond}')
            continue
        if market.get('closed') is not True:
            errors.append(f'Gamma market is not closed: {cond}')
        status = market.get('uma_resolution_status')
        if status and str(status).strip().lower() != 'resolved':
            errors.append(f'Gamma UMA status is not resolved: {cond} {status!r}')
        win = gamma_winner(market)
        if win is None:
            errors.append(f'Gamma winner is not definite: {cond}')
        else:
            counts['gamma_definite'] += 1

        cached = cache.get(cond)
        if not psr.definite_winner(cached):
            errors.append(f'settlement cache winner is not definite: {cond}')
        else:
            counts['cache_definite'] += 1
            if win is not None and win != {
                    'yes': bool(cached.get('yes')),
                    'no': bool(cached.get('no'))}:
                errors.append(
                    f'cache/Gamma winner mismatch: {cond} '
                    f'cache={cached!r} gamma={win!r}')
            elif win is not None:
                counts['gamma_cache_agree'] += 1

        gamma_ts = frt.parse_closed_time(market.get('closed_time'))
        sidecar_ts = resolution_times.get(cond)
        if gamma_ts is None:
            errors.append(f'Gamma closedTime is missing/invalid: {cond}')
        elif sidecar_ts is None:
            errors.append(f'resolution times missing Gamma closedTime: {cond}')
        else:
            counts['resolution_times'] += 1
            if int(float(sidecar_ts)) != int(gamma_ts):
                errors.append(
                    f'closedTime/Gamma mismatch: {cond} '
                    f'sidecar={sidecar_ts!r} gamma={gamma_ts}')
            else:
                counts['gamma_time_agree'] += 1

        gamma_end = frt.parse_closed_time(market.get('end_date'))
        universe_end = end_dates.get(cond)
        if require_end and gamma_end is not None and universe_end is None:
            errors.append(f'universe endDate missing for Gamma market: {cond}')
        elif gamma_end is not None and universe_end is not None:
            if int(gamma_end) != int(universe_end):
                errors.append(
                    f'endDate/Gamma mismatch: {cond} '
                    f'universe={universe_end!r} gamma={gamma_end}')
            else:
                counts['universe_end_agree'] += 1

        replay_win = (replay_settled or {}).get(cond)
        if replay_win is not None and win is not None:
            counts['replay_settlements_checked'] += 1
            if (bool(replay_win.get('yes')) != win['yes']
                    or bool(replay_win.get('no')) != win['no']):
                errors.append(
                    f'replay/Gamma winner mismatch: {cond} '
                    f'replay={replay_win!r} gamma={win!r}')
    return errors, counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('paths', nargs='*')
    ap.add_argument('--glob', action='append', default=None)
    ap.add_argument('--gamma-markets', required=True)
    ap.add_argument('--settled-file', required=True)
    ap.add_argument('--resolution-times', required=True)
    ap.add_argument('--universe-hist-file', default=None)
    ap.add_argument('--include-settled', action='store_true',
                    help='also audit every condition in the replay settled '
                         'maps, not only conditions with fills')
    ap.add_argument('--json-out', default=None)
    a = ap.parse_args()

    paths = list(a.paths)
    for pattern in (a.glob or []):
        paths.extend(glob.glob(pattern))
    paths = sorted({p for p in paths if is_replay_payload(p)})
    if not paths:
        ap.error('provide at least one replay JSON or --glob')

    fill_conditions, settled_conditions = load_replay_conditions(
        paths, include_settled=a.include_settled)
    conditions = fill_conditions | settled_conditions
    gamma, duplicates = load_gamma_markets(a.gamma_markets)
    with open(a.settled_file, encoding='utf-8') as fh:
        cache = {str(k).lower(): v for k, v in json.load(fh).items()}
    times = psr.load_resolution_times(a.resolution_times)
    end_dates = (load_end_dates(a.universe_hist_file)
                 if a.universe_hist_file else {})
    replay_settled = {}
    for path in paths:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
        for cond, win in (data.get('settled') or {}).items():
            replay_settled.setdefault(str(cond).lower(), win)

    errors, counts = audit_conditions(
        conditions, gamma, cache, times, end_dates, replay_settled,
        require_end=bool(end_dates))
    errors = [f'duplicate Gamma condition: {cond}' for cond in duplicates] + errors
    result = {
        'ok': not errors,
        'generated_utc': dt.datetime.now(dt.timezone.utc).strftime(
            '%Y-%m-%dT%H:%M:%SZ'),
        'replay_files': len(paths),
        'fill_conditions': len(fill_conditions),
        'settled_conditions': len(settled_conditions),
        'audited_conditions': len(conditions),
        'gamma_markets': len(gamma),
        'counts': counts,
        'errors': errors,
    }
    print(f"resolution audit: fills={len(fill_conditions):,} "
          f"gamma={len(gamma):,} errors={len(errors):,}")
    for err in errors[:30]:
        print('  ', err)
    if len(errors) > 30:
        print(f'  ... {len(errors) - 30} more')
    if a.json_out:
        with open(a.json_out, 'w', encoding='utf-8') as fh:
            json.dump(result, fh, indent=1)
            fh.write('\n')
    return 0 if not errors else 1


if __name__ == '__main__':
    sys.exit(main())
