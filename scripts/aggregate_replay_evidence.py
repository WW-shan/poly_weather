#!/usr/bin/env python3
"""Aggregate the frozen replay windows into auditable scope summaries.

The historical `summary.json` was produced by an ad-hoc command, so it could
not be regenerated or checked for scope membership.  This tool makes that step
deterministic:

  * every expected window must be present exactly once;
  * every replay payload must pass basic accounting closure checks;
  * per-window fill counts, shares and cost are rebuilt from the fill log;
  * scope totals and max/min fields are aggregated explicitly;
  * realized edge and total edge are reported as separate fields.

The legacy ``edge_c`` field is retained as an alias for
``realized_edge_c`` because earlier evidence used that definition.  New
readers should use the explicit fields.

Run:
  python3 scripts/aggregate_replay_evidence.py \
    --input-dir data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix \
    --out data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix/summary.json \
    --configs-out data/research/end_horizon/final_audit_2026-10-27_frozen_settlementfix/window_configs.json
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import pmlib


SCOPES = {
    'strict_8w': [f'strict__b__{day}.json' for day in range(14, 22)],
    'strict_oos': ['strict__b__13_oos.json', 'strict__b__22_oos.json',
                   'strict__b__23_oos.json'],
    'strict_120h': [f'strict__b120__w{i}.json' for i in range(1, 5)],
    '48h_8w': [f'48h__b__{day}.json' for day in range(14, 22)],
    '48h_oos': ['48h__b__13_oos.json', '48h__b__22_oos.json',
                '48h__b__23_oos.json'],
    '72h_8w': [f'72h__b__{day}.json' for day in range(14, 22)],
    '72h_oos': ['72h__b__13_oos.json', '72h__b__22_oos.json',
                '72h__b__23_oos.json'],
}

SUM_FIELDS = (
    'fills', 'buy_sh', 'buy_cost', 'realized_total', 'mark_pnl',
    'stale_mark_pnl', 'total', 'total_with_stale_marks', 'unresolved_cost',
    'stale_mark_cost', 'unknown_cost', 'due_open_cost', 'future_open_cost',
    'mark_conditions', 'stale_mark_conditions', 'unknown_conditions',
)
INT_SUM_FIELDS = {'fills', 'mark_conditions', 'stale_mark_conditions',
                  'unknown_conditions'}
MAX_FIELDS = {'maxdd': 'maxdd_mkt', 'maxinv': 'max_inv',
              'max_event': 'max_event_inv'}
OPTIONAL_MAX_FIELDS = {
    'maxdd_last_mid': 'maxdd_mkt_last_mid',
    'maxdd_cost': 'maxdd_mkt_cost',
}
OPTIONAL_MIN_FIELDS = {
    'fresh_book_coverage_min': 'fresh_book_coverage_min',
    'min_eq_mkt': 'min_eq_mkt',
}
REQUIRED_SUMMARY = SUM_FIELDS + tuple(MAX_FIELDS.values()) + (
    'merge_pnl', 'settle_pnl', 'merge_cost', 'settled_cost', 'closed_cost',
    'cash', 'min_cash', 'settlement_coverage', 'mark_age_med',
    'mark_age_max', 'stale_mark_age_med', 'stale_mark_age_max', 'min_eq_mkt',
)
PER_WINDOW_FIELDS = (
    'fills', 'buy_sh', 'buy_cost', 'merge_pnl', 'settle_pnl',
    'realized_total', 'mark_pnl', 'stale_mark_pnl', 'total',
    'total_with_stale_marks', 'stale_mark_cost', 'unknown_cost',
    'unresolved_cost', 'due_open_cost', 'future_open_cost',
    'settlement_coverage', 'maxdd_mkt', 'min_eq_mkt', 'max_inv',
    'max_event_inv', 'mark_conditions', 'stale_mark_conditions',
    'unknown_conditions', 'mark_age_med', 'mark_age_max',
    'stale_mark_age_med', 'stale_mark_age_max', 'cash', 'min_cash',
)

_B = re.compile(r'^(strict|48h|72h)__b__(\d+)(_oos)?$')
_B120 = re.compile(r'^strict__b120__w([1-4])$')
TOL = 1e-6


def classify_window(filename):
    """Return the evidence scope for a replay filename, or None."""
    stem = Path(filename).stem
    if _B120.fullmatch(stem):
        return 'strict_120h'
    m = _B.fullmatch(stem)
    if not m:
        return None
    horizon, day, oos = m.group(1), int(m.group(2)), bool(m.group(3))
    if 14 <= day <= 21 and not oos:
        return f'{horizon}_8w'
    if day in (13, 22, 23) and oos:
        return f'{horizon}_oos'
    return None


def expected_window_bounds(filename):
    """Return the exact start/end/cutoff encoded by an evidence filename.

    The evidence set is a fixed grid: daily 24h windows, 48h/72h grace
    sensitivities, and four overlapping 120h windows.  Validating the payload
    against the filename prevents a correctly-named but wrongly-populated
    window from entering a scope aggregate.
    """
    stem = Path(filename).stem
    m = _B120.fullmatch(stem)
    if m:
        index = int(m.group(1))
        start_day = 13 + index
        start = dt.datetime(2026, 10, start_day, 12, tzinfo=dt.timezone.utc)
        end = start + dt.timedelta(days=5)
        cutoff = end
    else:
        m = _B.fullmatch(stem)
        if not m:
            return None
        horizon, day, _oos = m.group(1), int(m.group(2)), bool(m.group(3))
        start = dt.datetime(2026, 10, day, 12, tzinfo=dt.timezone.utc)
        end = start + dt.timedelta(days=1)
        grace_days = {'strict': 0, '48h': 2, '72h': 3}[horizon]
        cutoff = end + dt.timedelta(days=grace_days)
    fmt = '%Y-%m-%dT%H:%M:%SZ'
    return dict(start=start.strftime(fmt), end=end.strftime(fmt),
                cutoff=cutoff.strftime(fmt))


def _finite(value, label):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f'{label} is not numeric: {value!r}')
    if not math.isfinite(float(value)):
        raise ValueError(f'{label} is not finite: {value!r}')


def _close(actual, expected, label, tol=TOL):
    scale = max(abs(float(actual)), abs(float(expected)))
    if abs(float(actual) - float(expected)) > tol + 1e-12 * scale:
        raise ValueError(
            f'{label} does not reconcile: got {actual!r}, want {expected!r}')


def validate_payload(payload, filename):
    """Fail closed on malformed or internally inconsistent replay output."""
    if not isinstance(payload, dict):
        raise ValueError(f'{filename}: payload is not an object')
    for key in ('summary', 'fills', 'start', 'end'):
        if key not in payload:
            raise ValueError(f'{filename}: missing {key!r}')
    summary = payload['summary']
    fills = payload['fills']
    if not isinstance(summary, dict) or not isinstance(fills, list):
        raise ValueError(f'{filename}: summary/fills have wrong types')
    expected = expected_window_bounds(filename)
    if expected is not None:
        for key in ('start', 'end'):
            if payload.get(key) != expected[key]:
                raise ValueError(
                    f'{filename}: {key} {payload.get(key)!r} != '
                    f'filename-implied {expected[key]!r}')
        cfg = payload.get('config')
        if not isinstance(cfg, dict):
            raise ValueError(f'{filename}: config is not an object')
        if cfg.get('settle_cutoff') != expected['cutoff']:
            raise ValueError(
                f'{filename}: settle_cutoff {cfg.get("settle_cutoff")!r} != '
                f'filename-implied {expected["cutoff"]!r}')
    for key in REQUIRED_SUMMARY:
        if key not in summary:
            raise ValueError(f'{filename}: summary missing {key!r}')
    nullable = {'mark_age_med', 'mark_age_max', 'stale_mark_age_med',
                'stale_mark_age_max'}
    for key in REQUIRED_SUMMARY:
        if summary[key] is None and key not in nullable:
            raise ValueError(f'{filename}: summary.{key} is null')
        if summary[key] is not None:
            _finite(summary[key], f'{filename}: summary.{key}')

    buy_sh = buy_cost = 0.0
    for index, fill in enumerate(fills):
        if not isinstance(fill, dict):
            raise ValueError(f'{filename}: fill {index} is not an object')
        size, price = fill.get('size'), fill.get('price')
        _finite(size, f'{filename}: fill {index}.size')
        _finite(price, f'{filename}: fill {index}.price')
        if float(size) <= 0.0 or not (0.0 <= float(price) <= 1.0):
            raise ValueError(f'{filename}: fill {index} has invalid size/price')
        buy_sh += float(size)
        buy_cost += float(size) * float(price)
        alloc = fill.get('sleeve_alloc')
        if alloc is not None:
            if not isinstance(alloc, dict):
                raise ValueError(f'{filename}: fill {index}.sleeve_alloc is not an object')
            for sleeve, qty in alloc.items():
                _finite(qty, f'{filename}: fill {index}.sleeve_alloc.{sleeve}')
                if float(qty) < -TOL:
                    raise ValueError(f'{filename}: fill {index} has negative sleeve size')
            _close(sum(float(x) for x in alloc.values()), size,
                   f'{filename}: fill {index} sleeve allocation')

    if int(summary['fills']) != len(fills):
        raise ValueError(f'{filename}: summary.fills != len(fills)')
    _close(summary['buy_sh'], buy_sh, f'{filename}: buy_sh from fills')
    _close(summary['buy_cost'], buy_cost, f'{filename}: buy_cost from fills')
    _close(summary['realized_total'],
           summary['merge_pnl'] + summary['settle_pnl'],
           f'{filename}: realized = merge + settle')
    _close(summary['total'], summary['realized_total'] + summary['mark_pnl'],
           f'{filename}: total = realized + mark')
    _close(summary['total_with_stale_marks'],
           summary['total'] + summary['stale_mark_pnl'],
           f'{filename}: total_with_stale = total + stale_mark')
    _close(summary['closed_cost'],
           summary['merge_cost'] + summary['settled_cost'],
           f'{filename}: closed_cost = merged + settled')
    _close(summary['unresolved_cost'],
           summary['due_open_cost'] + summary['future_open_cost']
           + summary['unknown_cost'],
           f'{filename}: unresolved = due + future + unknown')
    coverage_denom = summary['settled_cost'] + summary['due_open_cost']
    expected_coverage = (summary['settled_cost'] / coverage_denom
                         if coverage_denom > TOL else 1.0)
    _close(summary['settlement_coverage'], expected_coverage,
           f'{filename}: settlement coverage')
    if summary['cash'] < -TOL:
        raise ValueError(f'{filename}: negative ending cash')
    if summary['min_cash'] < -TOL:
        raise ValueError(f'{filename}: negative intra-window cash')
    if summary['buy_sh'] < -TOL or summary['buy_cost'] < -TOL:
        raise ValueError(f'{filename}: negative shares or buy cost')
    if summary['maxdd_mkt'] < -TOL or summary['max_inv'] < -TOL:
        raise ValueError(f'{filename}: negative maxDD/max inventory')
    if summary['max_event_inv'] < -TOL:
        raise ValueError(f'{filename}: negative max event inventory')


def _load_window(path):
    try:
        payload = pmlib.load_json_strict(path)
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValueError(f'{path}: cannot load replay JSON: {exc}') from exc
    validate_payload(payload, os.path.basename(path))
    return payload


def _file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load_inputs(input_dir):
    """Load the exact expected window set and reject unknown replay files."""
    expected = [name for names in SCOPES.values() for name in names]
    expected_set = set(expected)
    if len(expected_set) != len(expected):
        raise ValueError('duplicate window names in SCOPES')

    found = {}
    unknown = []
    for path in sorted(Path(input_dir).glob('*.json')):
        try:
            payload = pmlib.load_json_strict(path)
        except Exception:
            continue
        if not (isinstance(payload, dict)
                and {'summary', 'fills', 'start', 'end'} <= set(payload)):
            continue
        name = path.name
        if name not in expected_set:
            unknown.append(name)
        else:
            found[name] = payload
    missing = sorted(expected_set - set(found))
    if missing:
        raise ValueError(f'missing replay windows: {", ".join(missing)}')
    if unknown:
        raise ValueError(f'unassigned replay windows: {", ".join(sorted(unknown))}')
    return found


def _median_nonnull(values):
    values = [float(v) for v in values if v is not None]
    return statistics.median(values) if values else None


def _max_nonnull(values):
    values = [float(v) for v in values if v is not None]
    return max(values) if values else None


def _edge_c(pnl, shares):
    return (float(pnl) / float(shares) * 100.0) if shares else None


def aggregate_scope(payloads):
    summaries = [p['summary'] for p in payloads]
    result = {
        key: (int(sum(float(s[key]) for s in summaries))
              if key in INT_SUM_FIELDS
              else sum(float(s[key]) for s in summaries))
        for key in SUM_FIELDS
    }
    for out_key, source_key in MAX_FIELDS.items():
        result[out_key] = max(float(s[source_key]) for s in summaries)
    for out_key, source_key in OPTIONAL_MAX_FIELDS.items():
        vals = [float(s[source_key]) for s in summaries
                if s.get(source_key) is not None]
        if vals:
            result[out_key] = max(vals)
    for out_key, source_key in OPTIONAL_MIN_FIELDS.items():
        vals = [float(s[source_key]) for s in summaries
                if s.get(source_key) is not None]
        if vals:
            result[out_key] = min(vals)
    result.update(
        windows=len(summaries),
        positive_windows=sum(1 for s in summaries if s['realized_total'] > 0),
        realized_positive_windows=sum(
            1 for s in summaries if s['realized_total'] > 0),
        total_positive_windows=sum(1 for s in summaries if s['total'] > 0),
        min_due_coverage=min(float(s['settlement_coverage'])
                             for s in summaries),
        mark_age_med=_median_nonnull(s['mark_age_med'] for s in summaries),
        mark_age_max=_max_nonnull(s['mark_age_max'] for s in summaries),
        stale_mark_age_med=_median_nonnull(
            s['stale_mark_age_med'] for s in summaries),
        stale_mark_age_max=_max_nonnull(
            s['stale_mark_age_max'] for s in summaries),
    )
    shares = result['buy_sh']
    result.update(
        # Legacy aggregate field names retained for existing evidence readers.
        shares=result['buy_sh'],
        realized=result['realized_total'],
        mark=result['mark_pnl'],
        stale_mark=result['stale_mark_pnl'],
        total_with_stale=result['total_with_stale_marks'],
        realized_edge_c=_edge_c(result['realized_total'], shares),
        total_edge_c=_edge_c(result['total'], shares),
        total_with_stale_edge_c=_edge_c(result['total_with_stale_marks'], shares),
        fresh_mark_edge_c=_edge_c(result['mark_pnl'], shares),
        stale_mark_edge_c=_edge_c(result['stale_mark_pnl'], shares),
        edge_c=_edge_c(result['realized_total'], shares),
        edge_c_definition='legacy alias of realized_edge_c',
        realized_edge_c_definition='realized_total / buy_sh * 100',
        total_edge_c_definition='(realized_total + fresh mark) / buy_sh * 100',
    )
    return result


def build_summary(input_dir):
    payloads = load_inputs(input_dir)
    summary = {
        '_meta': {
            'schema_version': 2,
            'generator': 'scripts/aggregate_replay_evidence.py',
            'input_windows': sum(len(names) for names in SCOPES.values()),
            'scope_windows': {scope: len(names)
                              for scope, names in SCOPES.items()},
            'edge_definitions': {
                'realized_edge_c': 'realized_total / buy_sh * 100',
                'total_edge_c': '(realized_total + fresh mark) / buy_sh * 100',
                'edge_c': 'legacy alias of realized_edge_c',
            },
            'inputs': {
                name: _file_sha256(os.path.join(input_dir, name))
                for name in sorted(payloads)
            },
        },
    }
    for scope, names in SCOPES.items():
        ordered = [payloads[name] for name in names]
        summary[scope] = {
            'aggregate': aggregate_scope(ordered),
            'per_window': [
                dict(
                    file=name,
                    name=payload.get('name'),
                    start=payload.get('start'),
                    end=payload.get('end'),
                    cutoff=payload.get('config', {}).get('settle_cutoff'),
                    **{key: payload['summary'][key] for key in PER_WINDOW_FIELDS},
                    **{key: payload['summary'][key]
                       for key in (*OPTIONAL_MAX_FIELDS.values(),
                                   *OPTIONAL_MIN_FIELDS.values())
                       if key in payload['summary']},
                )
                for name, payload in zip(names, ordered)
            ],
        }
    return summary, payloads


def build_window_configs(payloads):
    return {
        name: {
            'config': payload.get('config', {}),
            'start': payload.get('start'),
            'end': payload.get('end'),
        }
        for name, payload in sorted(payloads.items())
    }


def _write_json(path, value):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp = f'{path}.{os.getpid()}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(value, fh, indent=1, sort_keys=True, allow_nan=False)
            fh.write('\n')
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--input-dir', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--configs-out')
    args = ap.parse_args(argv)

    try:
        summary, payloads = build_summary(args.input_dir)
    except ValueError as exc:
        print(f'aggregate_replay_evidence: FAIL: {exc}', file=sys.stderr)
        return 1
    _write_json(args.out, summary)
    if args.configs_out:
        _write_json(args.configs_out, build_window_configs(payloads))
    print(f'aggregate_replay_evidence: OK {len(payloads)} windows, '
          f'{len(SCOPES)} scopes -> {args.out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
