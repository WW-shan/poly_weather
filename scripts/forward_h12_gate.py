#!/usr/bin/env python3
"""Run the pre-registered 120h gates for the h12 arms.

The official start is each arm's first nonzero quote in start.json, not the
process start.  This tool refuses to run before the arm is old enough and
never substitutes marks for settlement.  Default is dry-run; pass --run to
execute carry_gate and save its output.

The B arm uses a 72h settlement lag in the coverage test because its low-band
positions end 24-48h after entry and the observed p99 resolution lag is 46.1h
(max 63.0h).  This changes only the coverage denominator; the 4c unit edge,
200-fill, $2K buy, equity and realized-cash drawdown gates are unchanged.
"""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time

import pmlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Mirror the target-replication purchase floor.  Zero-price mints and dust
# fills must never create inventory or inflate the fill-count gate.
MIN_PURCHASE_PRICE = 0.001
MIN_PURCHASE_SIZE = 1e-6
PURCHASE_EVS = ('fill', 'complete', 'complete_naked')

# Per-arm 120h unit-edge floors.  Most h12 arms were registered with the
# original 3.83c survival floor; the B arm's own preregistration
# (prereg_combined_q200_tail5_low_m3_s150_lowfirst_2026-10-25.json) explicitly
# requires 4.0c.  The runner must not silently apply the looser default to it.
UNIT_C_BY_ARM = {
    'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095': 4.0,
    'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095': 4.0,
    'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095': 4.0,
    'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095': 4.0,
    'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095': 4.0,
    'shadow_combined_lowonly_m3_s250_atcap3c_8095': 4.0,
    'shadow_combined_cap1000_q25_low20_atcap3c_8095': 4.0,
}

# B holds low-band positions for 24-48h.  The observed settlement lag for the
# frozen fill set is p95=44.6h, p99=46.1h, max=63.0h.  A 72h lag is therefore
# a safety margin that excludes only positions whose market has not had a fair
# chance to resolve.  It does not relax the edge/fill/equity/drawdown gates.
SETTLE_LAG_H_BY_ARM = {
    'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095': 72.0,
    'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095': 72.0,
    'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095': 72.0,
    'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095': 72.0,
    'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095': 72.0,
    'shadow_combined_lowonly_m3_s250_atcap3c_8095': 72.0,
    'shadow_combined_cap1000_q25_low20_atcap3c_8095': 72.0,
}


# Only the registered production arm has an authorized live capital cap here.
CAP_BY_ARM = {
    'shadow_combined_cap1000_q25_low20_atcap3c_8095': 1000.0,
}


def cap_for(name):
    return CAP_BY_ARM.get(name)

def unit_c_for(name):
    return float(UNIT_C_BY_ARM.get(name, 3.83))


def settle_lag_hours_for(name):
    return float(SETTLE_LAG_H_BY_ARM.get(name, 0.0))


def parse_utc(s):
    return dt.datetime.fromisoformat(s.replace('Z', '+00:00'))


def load_arms(path):
    data = json.load(open(path, encoding='utf-8'))
    return data.get('arms') or {}, data.get('pending') or []


def age_hours(first, now):
    return (parse_utc(now) - parse_utc(first)).total_seconds() / 3600.0


def stages_for(first, now, min_age=120.0):
    age = age_hours(first, now)
    out = []
    if age >= min_age:
        out.append('120h')
    return out, age


def gate_cmd(state_dir, first, min_unit_c=3.83, settle_lag_hours=0.0):
    cmd = [sys.executable, os.path.join(ROOT, 'scripts/carry_gate.py'),
           state_dir, '--since', first, '--min-age', '120',
           '--min-unit-c', f'{float(min_unit_c):g}', '--min-fills', '200',
           '--min-buy', '2000']
    if float(settle_lag_hours) > 0:
        cmd += ['--settle-lag-hours', f'{float(settle_lag_hours):g}']
    return cmd


def band_cmd(state_dir, first, out_json):
    return [sys.executable, os.path.join(ROOT, 'scripts/forward_band_report.py'),
            state_dir, '--since', first, '--json', out_json]


def parse_canonical_gate_row(output, arm_name):
    """Parse the single carry_gate row that owns both metrics and verdict."""
    prefix = str(arm_name)
    matches = []
    for line in output.splitlines():
        parts = line.split()
        if (len(parts) < 13 or parts[0] != prefix
                or not parts[11].endswith('%')):
            continue
        try:
            verdict_tokens = [
                token for token in parts[12:]
                if token == 'PASS' or token.startswith(('FAIL:', 'LT_'))
            ]
            matches.append(dict(
                arm=parts[0],
                age_h=float(parts[1]),
                fills=int(parts[2].replace(',', '')),
                buy=float(parts[3].replace(',', '')),
                edge_pct=float(parts[4].replace(',', '')),
                unit_c=float(parts[5].replace(',', '')),
                realized=float(parts[6].replace(',', '')),
                equity=float(parts[7].replace(',', '')),
                max_inv=float(parts[8].replace(',', '')),
                cash_dd=float(parts[9].replace(',', '')),
                open_cost=float(parts[10].replace(',', '')),
                coverage=float(parts[11].rstrip('%')) / 100.0,
                verdict=parts[12],
                verdict_tokens=verdict_tokens,
            ))
        except (IndexError, TypeError, ValueError, OverflowError):
            return None, 'carry-gate metric row is malformed'
    if not matches:
        return None, 'report has no carry-gate metric row'
    if len(matches) != 1:
        return None, 'report has multiple carry-gate rows for the arm'
    return matches[0], ''


def parse_gate_metrics(output, arm_name):
    """Compatibility wrapper returning metrics from the canonical row."""
    row, error = parse_canonical_gate_row(output, arm_name)
    return (None, error) if row is None else (row, '')


def gate_metric_failures(metrics, arm_name, *, min_age=120.0,
                         min_unit_c=None, min_fills=200, min_buy=2000.0,
                         min_cov=0.95, maxdd_frac=0.25, cap=None):
    """Return every frozen-gate dimension not satisfied by a report row."""
    if not isinstance(metrics, dict):
        return ['missing metrics']
    required = ('age_h', 'fills', 'buy', 'edge_pct', 'unit_c', 'realized',
                'equity', 'max_inv', 'cash_dd', 'open_cost', 'coverage')
    failures = []
    for field in required:
        try:
            value = float(metrics[field])
        except (KeyError, TypeError, ValueError, OverflowError):
            return [f'{field}=missing']
        if not math.isfinite(value):
            return [f'{field}=nonfinite']
    authoritative_peak = ('peak_open_cost' in metrics
                          or 'peak_inventory_shares' in metrics)
    if authoritative_peak:
        for field in ('peak_open_cost', 'peak_inventory_shares',
                      'open_inventory_shares'):
            try:
                value = float(metrics[field])
            except (KeyError, TypeError, ValueError, OverflowError):
                return [f'{field}=missing']
            if not math.isfinite(value):
                return [f'{field}=nonfinite']
    expected_unit = max(
        3.83, float(unit_c_for(arm_name) if min_unit_c is None
                    else min_unit_c))
    if metrics['age_h'] < min_age:
        failures.append(f"age={metrics['age_h']:.2f}h")
    if metrics['fills'] < min_fills:
        failures.append(f"fills={metrics['fills']}")
    if metrics['buy'] < min_buy:
        failures.append(f"buy={metrics['buy']:.2f}")
    if metrics['realized'] <= 0:
        failures.append('realized<=0')
    if metrics['equity'] <= 0:
        failures.append('equity<=0')
    if not 0.0 <= metrics['coverage'] <= 1.0 or metrics['coverage'] < min_cov:
        failures.append(f"coverage={metrics['coverage']:.4f}")
    if metrics['unit_c'] < expected_unit:
        failures.append(f"unit={metrics['unit_c']:.2f}c")
    if metrics['edge_pct'] <= 0:
        failures.append('edge<=0')
    if metrics['cash_dd'] < 0:
        failures.append('cashDD<0')
    if cap is None:
        failures.append('cap=missing')
    if cap is not None and metrics['cash_dd'] >= float(cap) * maxdd_frac:
        failures.append(f"cashDD={metrics['cash_dd']:.2f}")
    if metrics['max_inv'] < 0:
        failures.append(f"maxinv={metrics['max_inv']:.2f}")
    if not authoritative_peak and (
            cap is not None and metrics['max_inv'] > float(cap) + 1e-9):
        failures.append(f"maxinv={metrics['max_inv']:.2f}")
    if metrics['open_cost'] < 0 or (
            cap is not None and metrics['open_cost'] > float(cap) + 1e-9):
        failures.append(f"open={metrics['open_cost']:.2f}")
    if authoritative_peak:
        if metrics['peak_inventory_shares'] < 0:
            failures.append(
                f"peakshares={metrics['peak_inventory_shares']:.2f}")
        if metrics['open_inventory_shares'] < 0:
            failures.append(
                f"openshares={metrics['open_inventory_shares']:.2f}")
        if metrics['peak_open_cost'] < 0:
            failures.append(f"peakopen={metrics['peak_open_cost']:.2f}")
        elif (cap is not None
              and metrics['peak_open_cost'] > float(cap) + 1e-9):
            failures.append(f"peakopen={metrics['peak_open_cost']:.2f}")
    return failures


def _coerce_timestamp(value, field):
    """Return a finite epoch timestamp for gate inputs."""
    if value is None:
        value = time.time()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        ts = float(value)
    else:
        try:
            ts = parse_utc(str(value)).timestamp()
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{field} is not a valid UTC timestamp') from exc
    if not math.isfinite(ts) or ts <= 0:
        raise ValueError(f'{field} must be a finite positive timestamp')
    return ts


def _validate_event_booking_ts(event, index):
    raw = event.get('ts')
    if isinstance(raw, bool):
        raise ValueError(
            f'canonical event tape row {index} has invalid booking timestamp')
    try:
        ts = float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f'canonical event tape row {index} has invalid booking timestamp') from exc
    if not math.isfinite(ts) or ts <= 0:
        raise ValueError(
            f'canonical event tape row {index} has invalid booking timestamp')
    return ts


def _read_stable_snapshot(path, label):
    """Read one file and return bytes, stat, and SHA-256 if it stayed stable."""
    try:
        with open(path, 'rb') as fh:
            before = os.fstat(fh.fileno())
            raw = fh.read()
            after = os.fstat(fh.fileno())
    except OSError as exc:
        raise ValueError(f'cannot read {label}: {exc}') from exc
    if (before.st_size != len(raw) or after.st_size != len(raw)
            or after.st_mtime_ns != before.st_mtime_ns):
        raise ValueError(f'{label} changed while being read')
    return raw, after, hashlib.sha256(raw).hexdigest()


def _load_committed_events(state, events_path):
    """Read exactly the event prefix committed by ``state.ev_size``.

    The paper WAL writes events first, then records their byte size in state.
    A canonical gate must never consume bytes beyond that committed prefix: a
    crash between those two operations leaves a suffix whose accounting state
    was never saved.  We fail closed on any size mismatch or torn tail rather
    than silently using plausible-looking uncommitted rows.
    """
    committed = state.get('ev_size')
    if (not isinstance(committed, int) or isinstance(committed, bool)
            or committed < 0):
        raise ValueError('state.ev_size is missing or invalid')
    raw, after, digest = _read_stable_snapshot(
        events_path, 'canonical event tape')
    if len(raw) < committed:
        raise ValueError(
            f'event ledger is missing committed rows: size {len(raw)} '
            f'< state.ev_size {committed}')
    if len(raw) > committed:
        raise ValueError(
            f'event ledger has an uncommitted suffix: size {len(raw)} '
            f'> state.ev_size {committed}')
    if raw and not raw.endswith(b'\n'):
        raise ValueError('event ledger has a torn final row at state.ev_size')
    events = []
    for lineno, raw_line in enumerate(raw.splitlines(), 1):
        if not raw_line.strip():
            continue
        try:
            event = pmlib.loads_strict(raw_line.decode('utf-8'))
        except Exception as exc:
            raise ValueError(
                f'event ledger row {lineno} is malformed: '
                f'{type(exc).__name__}: {exc}') from exc
        if not isinstance(event, dict):
            raise ValueError(f'event ledger row {lineno} is not an object')
        events.append(event)
    return events, after, digest


def _finite_number(value, label):
    if isinstance(value, bool):
        raise ValueError(f'{label} is invalid')
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{label} is invalid') from exc
    if not math.isfinite(number):
        raise ValueError(f'{label} is invalid')
    return number


def _frozen_end(value, label):
    """Return an epoch and canonical UTC end string for frozen metadata."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label} is missing or invalid')
    try:
        parsed = parse_utc(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{label} is not a valid UTC timestamp') from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f'{label} must include a UTC offset')
    epoch = parsed.astimezone(dt.timezone.utc).timestamp()
    if not math.isfinite(epoch) or epoch <= 0:
        raise ValueError(f'{label} is not a valid UTC timestamp')
    canonical = dt.datetime.fromtimestamp(
        epoch, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return epoch, canonical


def _position_metadata(state, state_positions):
    """Validate frozen end/slug/condition metadata for current positions."""
    if not isinstance(state_positions, dict):
        raise ValueError('canonical state positions is not an object')
    end_rows = state.get('_end')
    book_rows = state.get('_books_last')
    if end_rows is None:
        end_rows = {}
    if book_rows is None:
        book_rows = {}
    if not isinstance(end_rows, dict):
        raise ValueError('canonical state _end is not an object')
    if not isinstance(book_rows, dict):
        raise ValueError('canonical state _books_last is not an object')

    ends = {}
    end_epochs = {}
    slugs = {}

    def register_end(cond, value, label):
        epoch, canonical = _frozen_end(value, label)
        prior = end_epochs.get(cond)
        if prior is not None and abs(prior - epoch) > 1e-6:
            raise ValueError(
                f'canonical frozen end metadata disagrees for {cond!r}')
        end_epochs[cond] = epoch
        ends[cond] = canonical

    def register_slug(cond, value, label):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'{label} is missing or invalid')
        prior = slugs.get(cond)
        if prior is not None and prior != value:
            raise ValueError(
                f'canonical frozen slug metadata disagrees for {cond!r}')
        slugs[cond] = value

    for cond, value in end_rows.items():
        if not isinstance(cond, str) or not cond:
            raise ValueError('canonical _end has an invalid condition identity')
        register_end(cond, value, f'canonical _end[{cond!r}]')

    for cond, book in book_rows.items():
        if not isinstance(cond, str) or not cond:
            raise ValueError(
                'canonical _books_last has an invalid condition identity')
        if not isinstance(book, dict):
            raise ValueError(
                f'canonical _books_last[{cond!r}] is not an object')
        if (book.get('cond') is not None
                and book.get('cond') != cond):
            raise ValueError(
                f'canonical _books_last condition mapping disagrees for '
                f'{cond!r}')
        if book.get('end') is not None:
            register_end(cond, book['end'],
                         f'canonical _books_last[{cond!r}].end')
        if book.get('slug') is not None:
            register_slug(cond, book['slug'],
                          f'canonical _books_last[{cond!r}].slug')
        elif book.get('empty') is not True:
            raise ValueError(
                f'canonical _books_last[{cond!r}] has no slug mapping')

    for cond, raw in state_positions.items():
        if not isinstance(cond, str) or not cond:
            raise ValueError(
                'canonical state positions has an invalid condition identity')
        if not isinstance(raw, dict):
            raise ValueError(
                f'canonical state position {cond!r} is not an object')
        if (raw.get('cond') is not None and raw.get('cond') != cond):
            raise ValueError(
                f'canonical state position condition mapping disagrees for '
                f'{cond!r}')
        if raw.get('end') is None:
            raise ValueError(
                f'canonical state position {cond!r} has no frozen end')
        register_end(cond, raw.get('end'),
                     f'canonical state position {cond!r} end')
        if raw.get('slug') is None:
            raise ValueError(
                f'canonical state position {cond!r} has no slug mapping')
        register_slug(cond, raw.get('slug'),
                      f'canonical state position {cond!r} slug')
    return dict(ends=ends, end_epochs=end_epochs, slugs=slugs)


def _event_metadata_map(events, state_metadata):
    """Freeze event-only end/slug metadata per condition across the tape."""
    event_ends = {}
    event_end_epochs = {}
    event_slugs = {}
    for index, event in enumerate(events, 1):
        cond = event.get('cond')
        if not isinstance(cond, str) or not cond:
            continue
        if event.get('end') is not None:
            epoch, canonical = _frozen_end(
                event.get('end'), f'canonical event tape row {index} end')
            state_end = state_metadata['end_epochs'].get(cond)
            if state_end is not None and abs(state_end - epoch) > 1e-6:
                raise ValueError(
                    f'canonical event tape row {index} end metadata disagrees '
                    f'with state metadata for {cond!r}')
            prior = event_end_epochs.get(cond)
            if prior is not None and abs(prior - epoch) > 1e-6:
                raise ValueError(
                    f'canonical event tape row {index} end metadata conflicts '
                    f'with the first event end for {cond!r}')
            event_end_epochs[cond] = epoch
            event_ends[cond] = canonical
        if event.get('slug') is not None:
            slug = event.get('slug')
            if not isinstance(slug, str) or not slug.strip():
                raise ValueError(
                    f'canonical event tape row {index} slug is invalid')
            state_slug = state_metadata['slugs'].get(cond)
            if state_slug is not None and state_slug != slug:
                raise ValueError(
                    f'canonical event tape row {index} slug metadata disagrees '
                    f'with state metadata for {cond!r}')
            prior = event_slugs.get(cond)
            if prior is not None and prior != slug:
                raise ValueError(
                    f'canonical event tape row {index} slug metadata conflicts '
                    f'with the first event slug for {cond!r}')
            event_slugs[cond] = slug
    return dict(
        ends=event_ends,
        end_epochs=event_end_epochs,
        slugs=event_slugs)


def _validate_event_frozen_metadata(event, index, metadata, booking_ts):
    """Reject event metadata that contradicts the frozen state mappings."""
    cond = event.get('cond')
    state_end = metadata['end_epochs'].get(cond)
    resolved_end = state_end
    if event.get('end') is not None:
        epoch, _canonical = _frozen_end(
            event.get('end'), f'canonical event tape row {index} end')
        if state_end is not None and abs(state_end - epoch) > 1e-6:
            raise ValueError(
                f'canonical event tape row {index} end metadata disagrees '
                f'with state position for {cond!r}')
        resolved_end = epoch
    typ = event.get('ev')
    if typ in PURCHASE_EVS or typ == 'settle':
        if resolved_end is None:
            raise ValueError(
                f'canonical {typ} row {index} has no validated market end')
        if typ in PURCHASE_EVS and booking_ts >= resolved_end:
            raise ValueError(
                f'canonical purchase row {index} is not before market end')
        if typ == 'settle' and booking_ts < resolved_end:
            raise ValueError(
                f'canonical settle row {index} is before market end')
    if event.get('slug') is not None:
        slug = event.get('slug')
        if not isinstance(slug, str) or not slug.strip():
            raise ValueError(
                f'canonical event tape row {index} slug is invalid')
        frozen = metadata['slugs'].get(cond)
        if frozen is not None and frozen != slug:
            raise ValueError(
                f'canonical event tape row {index} slug metadata disagrees '
                f'with state position for {cond!r}')


def _validate_canonical_event_fields(event, index):
    """Validate fields that can affect canonical inventory or cash metrics."""
    typ = event.get('ev')
    cond = event.get('cond')
    if typ in ('fill', 'complete', 'complete_naked',
               'flatten', 'flatten_naked', 'merge', 'settle'):
        if not isinstance(cond, str) or not cond:
            raise ValueError(
                f'canonical event tape row {index} has no condition identity')
    if typ in PURCHASE_EVS:
        if event.get('leg') not in ('yes', 'no'):
            raise ValueError(
                f'canonical event tape row {index} has invalid leg')
        size = _finite_number(
            event.get('size'), f'canonical event tape row {index} size')
        price = _finite_number(
            event.get('price'), f'canonical event tape row {index} price')
        if (size < MIN_PURCHASE_SIZE
                or not MIN_PURCHASE_PRICE <= price <= 1):
            raise ValueError(
                f'canonical event tape row {index} has invalid size or price')
    elif typ in ('flatten', 'flatten_naked'):
        if event.get('leg') not in ('yes', 'no'):
            raise ValueError(
                f'canonical event tape row {index} has invalid leg')
        size = _finite_number(
            event.get('size'), f'canonical event tape row {index} size')
        if size <= 0:
            raise ValueError(
                f'canonical event tape row {index} has invalid size')
        _finite_number(
            event.get('pnl', 0.0),
            f'canonical event tape row {index} pnl')
        if event.get('avg') is not None:
            _finite_number(
                event.get('avg'), f'canonical event tape row {index} avg')
    elif typ == 'merge':
        size = _finite_number(
            event.get('size'), f'canonical event tape row {index} size')
        if size <= 0:
            raise ValueError(
                f'canonical event tape row {index} has invalid size')
        _finite_number(
            event.get('gain', 0.0),
            f'canonical event tape row {index} gain')
    elif typ == 'settle':
        for key in ('yes', 'no', 'payout', 'pnl'):
            _finite_number(
                event.get(key, 0.0),
                f'canonical event tape row {index} {key}')


def _settle_winner(event, index):
    """Return a consistent optional settlement winner, or None if absent."""
    keys = ('winner', 'resolution_yes', 'resolution_no')
    if not any(key in event for key in keys):
        return None

    derived = set()
    if 'winner' in event:
        winner = event.get('winner')
        if winner not in ('yes', 'no'):
            raise ValueError(
                f'canonical settle row {index} has an invalid winner')
        derived.add(winner)

    if 'resolution_yes' in event:
        resolution_yes = event.get('resolution_yes')
        if not isinstance(resolution_yes, bool):
            raise ValueError(
                f'canonical settle row {index} has invalid resolution_yes')
        derived.add('yes' if resolution_yes else 'no')

    if 'resolution_no' in event:
        resolution_no = event.get('resolution_no')
        if not isinstance(resolution_no, bool):
            raise ValueError(
                f'canonical settle row {index} has invalid resolution_no')
        derived.add('no' if resolution_no else 'yes')

    if len(derived) != 1:
        raise ValueError(
            f'canonical settle row {index} resolution metadata is '
            'inconsistent')
    return next(iter(derived))


def _replay_peak_inventory(events, since, metadata):
    """Replay committed booking-time events into peak/current inventory.

    The cap is dollar-based, so track both shares and cost basis.  Missing
    inventory history is not equivalent to zero: every reduction must have a
    matching purchase history, settlements must match the replayed position,
    and any over-reduction fails closed.
    """
    indexed = []
    for index, event in enumerate(events, 1):
        ts = _validate_event_booking_ts(event, index)
        _validate_event_frozen_metadata(event, index, metadata, ts)
        indexed.append((ts, index, event))
    indexed.sort(key=lambda row: (row[0], row[1]))

    inventory = {}
    cash_events = []

    def row_for(cond):
        return inventory.setdefault(cond, dict(
            yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))

    def tolerance(left, right):
        return max(1e-9, 1e-9 * max(abs(left), abs(right), 1.0))

    def totals():
        shares = sum(row['yes'] + row['no'] for row in inventory.values())
        cost = sum(row['yes_cost'] + row['no_cost']
                   for row in inventory.values())
        return shares, cost

    def cleanup(cond, row):
        for leg in ('yes', 'no'):
            if row[leg] < -1e-9:
                raise ValueError(
                    f'canonical inventory replay made {leg} shares negative')
            if row[leg] <= 1e-9:
                row[leg] = 0.0
                row[leg + '_cost'] = 0.0
            if row[leg + '_cost'] < -1e-9:
                raise ValueError(
                    f'canonical inventory replay made {leg} cost negative')
            if row[leg] <= 1e-9:
                row[leg + '_cost'] = 0.0
        if row['yes'] <= 1e-9 and row['no'] <= 1e-9:
            inventory.pop(cond, None)

    def apply(event, index):
        typ = event.get('ev')
        cond = event.get('cond')
        if typ in PURCHASE_EVS:
            leg = event.get('leg')
            size = _finite_number(
                event.get('size'), f'canonical event tape row {index} size')
            price = _finite_number(
                event.get('price'), f'canonical event tape row {index} price')
            if (size < MIN_PURCHASE_SIZE
                    or not MIN_PURCHASE_PRICE <= price <= 1):
                raise ValueError(
                    f'canonical purchase row {index} violates minimum '
                    'size or price')
            row = row_for(cond)
            row[leg] += size
            row[leg + '_cost'] += size * price
            return
        if typ in ('flatten', 'flatten_naked'):
            leg = event.get('leg')
            size = _finite_number(
                event.get('size'), f'canonical event tape row {index} size')
            row = inventory.get(cond)
            if row is None:
                raise ValueError(
                    f'canonical flatten row {index} has no inventory')
            if size > row[leg] + tolerance(size, row[leg]):
                raise ValueError(
                    f'canonical flatten row {index} exceeds inventory')
            if row[leg] <= 1e-9:
                raise ValueError(
                    f'canonical flatten row {index} has zero inventory')
            replay_avg = row[leg + '_cost'] / row[leg]
            event_avg = _finite_number(
                event.get('avg'),
                f'canonical event tape row {index} avg')
            price = _finite_number(
                event.get('price'),
                f'canonical event tape row {index} price')
            event_pnl = _finite_number(
                event.get('pnl'),
                f'canonical event tape row {index} pnl')
            if not 0 <= event_avg <= 1:
                raise ValueError(
                    f'canonical flatten row {index} has invalid average cost')
            if not 0 <= price <= 1:
                raise ValueError(
                    f'canonical flatten row {index} has invalid price')
            if abs(event_avg - replay_avg) > tolerance(
                    event_avg, replay_avg):
                raise ValueError(
                    f'canonical flatten row {index} avg does not match '
                    'replay cost basis')
            expected_pnl = (price - replay_avg) * size
            if abs(event_pnl - expected_pnl) > tolerance(
                    event_pnl, expected_pnl):
                raise ValueError(
                    f'canonical flatten row {index} pnl does not match '
                    'replay cash delta')
            row[leg] -= size
            row[leg + '_cost'] -= replay_avg * size
            cleanup(cond, row)
            cash_events.append(dict(
                event, ev='flatten', ts=ts, pnl=expected_pnl))
            return
        if typ == 'merge':
            size = _finite_number(
                event.get('size'), f'canonical event tape row {index} size')
            row = inventory.get(cond)
            if row is None:
                raise ValueError(
                    f'canonical merge row {index} has no inventory')
            matched = min(row['yes'], row['no'])
            if size > matched + tolerance(size, matched):
                raise ValueError(
                    f'canonical merge row {index} exceeds paired inventory')
            yes_avg = row['yes_cost'] / row['yes'] if row['yes'] else 0.0
            no_avg = row['no_cost'] / row['no'] if row['no'] else 0.0
            event_yes_avg = _finite_number(
                event.get('yes_avg'),
                f'canonical event tape row {index} yes_avg')
            event_no_avg = _finite_number(
                event.get('no_avg'),
                f'canonical event tape row {index} no_avg')
            event_gain = _finite_number(
                event.get('gain'),
                f'canonical event tape row {index} gain')
            if not 0 <= event_yes_avg <= 1 or not 0 <= event_no_avg <= 1:
                raise ValueError(
                    f'canonical merge row {index} has invalid average costs')
            if (abs(event_yes_avg - yes_avg) > tolerance(
                    event_yes_avg, yes_avg)
                    or abs(event_no_avg - no_avg) > tolerance(
                        event_no_avg, no_avg)):
                raise ValueError(
                    f'canonical merge row {index} averages do not match '
                    'replay cost basis')
            expected_gain = size * (1.0 - yes_avg - no_avg)
            if abs(event_gain - expected_gain) > tolerance(
                    event_gain, expected_gain):
                raise ValueError(
                    f'canonical merge row {index} gain does not match '
                    'replay cash delta')
            row['yes'] -= size
            row['no'] -= size
            row['yes_cost'] -= yes_avg * size
            row['no_cost'] -= no_avg * size
            cleanup(cond, row)
            cash_events.append(dict(
                event, ev='merge', ts=ts, gain=expected_gain))
            return
        if typ == 'settle':
            row = inventory.get(cond)
            yes = _finite_number(
                event.get('yes', 0.0),
                f'canonical event tape row {index} yes')
            no = _finite_number(
                event.get('no', 0.0),
                f'canonical event tape row {index} no')
            if row is None:
                raise ValueError(
                    f'canonical settle row {index} has no inventory')
            if (abs(yes - row['yes']) > tolerance(yes, row['yes'])
                    or abs(no - row['no']) > tolerance(no, row['no'])):
                raise ValueError(
                    f'canonical settle row {index} does not match inventory')
            payout = _finite_number(
                event.get('payout'),
                f'canonical event tape row {index} payout')
            event_pnl = _finite_number(
                event.get('pnl'),
                f'canonical event tape row {index} pnl')
            resolution_winner = _settle_winner(event, index)
            if payout < 0:
                raise ValueError(
                    f'canonical settle row {index} has negative payout')
            if resolution_winner is not None:
                expected_payout = row[resolution_winner]
                if abs(payout - expected_payout) > tolerance(
                        payout, expected_payout):
                    raise ValueError(
                        f'canonical settle row {index} winner '
                        f'{resolution_winner!r} payout does not match held '
                        'winner quantity')
            elif (payout > tolerance(payout, 0.0)
                  and abs(payout - row['yes']) > tolerance(
                      payout, row['yes'])
                  and abs(payout - row['no']) > tolerance(
                      payout, row['no'])):
                raise ValueError(
                    f'canonical settle row {index} payout does not match '
                    'either held quantity')
            cost_basis = row['yes_cost'] + row['no_cost']
            expected_pnl = payout - cost_basis
            if abs(event_pnl - expected_pnl) > tolerance(
                    event_pnl, expected_pnl):
                raise ValueError(
                    f'canonical settle row {index} pnl does not match '
                    'replay cash delta')
            inventory.pop(cond, None)
            normalized = dict(event, ev='settle', ts=ts, pnl=expected_pnl)
            if resolution_winner is not None:
                normalized['winner'] = resolution_winner
            cash_events.append(normalized)

    opening_shares = opening_cost = None
    peak_shares = peak_cost = 0.0
    for ts, index, event in indexed:
        if opening_shares is None and ts >= since:
            opening_shares, opening_cost = totals()
            peak_shares = max(peak_shares, opening_shares)
            peak_cost = max(peak_cost, opening_cost)
        apply(event, index)
        shares, cost = totals()
        if shares < -1e-9 or cost < -1e-9:
            raise ValueError('canonical inventory replay became negative')
        if ts >= since:
            peak_shares = max(peak_shares, shares)
            peak_cost = max(peak_cost, cost)
    if opening_shares is None:
        opening_shares, opening_cost = totals()
        peak_shares = max(peak_shares, opening_shares)
        peak_cost = max(peak_cost, opening_cost)
    shares, cost = totals()
    return dict(
        opening_shares=opening_shares, opening_cost=opening_cost,
        open_inventory_shares=shares, open_cost=cost,
        peak_inventory_shares=peak_shares, peak_open_cost=peak_cost,
        positions={cond: dict(row) for cond, row in inventory.items()},
        cash_events=cash_events)


def _reconcile_replay_positions(replay_positions, state_positions, metadata):
    """Require replay inventory and state.positions to describe one book."""
    if not isinstance(state_positions, dict):
        raise ValueError('canonical state positions is not an object')

    fields = ('yes', 'no', 'yes_cost', 'no_cost')
    tolerance = 1e-6

    def validated(cond, raw):
        if not isinstance(raw, dict):
            raise ValueError(
                f'canonical state position {cond!r} is not an object')
        row = {}
        for field in fields:
            value = _finite_number(
                raw.get(field),
                f'canonical state position {cond!r} {field}')
            if value < 0:
                raise ValueError(
                    f'canonical state position {cond!r} {field} is negative')
            row[field] = value
        return row

    reconciled = {}
    for cond, replay in replay_positions.items():
        raw = state_positions.get(cond)
        if raw is None:
            raise ValueError(
                f'canonical replay inventory position {cond!r} is missing '
                'from state.positions')
        state_row = validated(cond, raw)
        for field in fields:
            if abs(replay[field] - state_row[field]) > tolerance:
                raise ValueError(
                    f'canonical replay inventory position {cond!r} {field} '
                    'does not match state.positions')
        merged = dict(raw)
        for field in fields:
            merged[field] = replay[field]
        merged['end'] = metadata['ends'][cond]
        merged['slug'] = metadata['slugs'][cond]
        reconciled[cond] = merged

    for cond, raw in state_positions.items():
        if cond in replay_positions:
            continue
        state_row = validated(cond, raw)
        if any(abs(state_row[field]) > tolerance for field in fields):
            raise ValueError(
                f'canonical state position {cond!r} has inventory with no '
                'matching replay fill')
    return reconciled


def _canonical_metrics_from_events(arm, state, source, events, *, now, since,
                                   cap, settle_lag_hours):
    """Compute canonical 120h metrics from booking-time committed events."""
    import carry_gate as cg

    now = float(now)
    since = float(since)
    cutoff_events = []
    window_events = []
    for index, event in enumerate(events, 1):
        event_ts = _validate_event_booking_ts(event, index)
        if event_ts > now + 1e-9:
            raise ValueError(
                f'canonical event tape row {index} is future-dated by booking ts')
        if event_ts < now:
            _validate_canonical_event_fields(event, index)
            cutoff_events.append(event)
            if event_ts >= since:
                window_events.append(event)

    fills = [event for event in window_events if event.get('ev') == 'fill']
    buy = 0.0
    buy_sh = 0.0
    for event in fills:
        cond = event.get('cond')
        leg = event.get('leg')
        if not isinstance(cond, str) or not cond or leg not in ('yes', 'no'):
            raise ValueError('canonical fill has invalid condition or leg')
        size_raw, price_raw = event.get('size'), event.get('price')
        if isinstance(size_raw, bool) or isinstance(price_raw, bool):
            raise ValueError('canonical fill has invalid size or price')
        try:
            size = float(size_raw)
            price = float(price_raw)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError('canonical fill has invalid size or price') from exc
        if (not math.isfinite(size) or size <= 0
                or not math.isfinite(price) or not 0 <= price <= 1):
            raise ValueError('canonical fill has invalid size or price')
        buy += size * price
        buy_sh += size

    state_positions = state.get('positions')
    if not isinstance(state_positions, dict):
        raise ValueError('canonical state positions is not an object')
    state_metadata = _position_metadata(state, state_positions)
    event_metadata = _event_metadata_map(events, state_metadata)
    metadata = dict(
        ends={**state_metadata['ends'], **event_metadata['ends']},
        end_epochs={
            **state_metadata['end_epochs'], **event_metadata['end_epochs']},
        slugs={**state_metadata['slugs'], **event_metadata['slugs']})
    inventory = _replay_peak_inventory(cutoff_events, since, metadata)
    positions = _reconcile_replay_positions(
        inventory['positions'], state_positions, metadata)
    cash_events = inventory['cash_events']
    window_cash_events = [
        event for event in cash_events
        if float(event['ts']) >= since]
    realized = sum(
        float(event['gain']) if event.get('ev') == 'merge'
        else float(event['pnl'])
        for event in window_cash_events)
    opening_shares = inventory['opening_shares']
    opening_cost = inventory['opening_cost']
    coverage = cg.settle_coverage(
        positions, cash_events, now=now,
        settle_lag_hours=settle_lag_hours)
    cash_stats = cg.cash_drawdown_stats(window_cash_events)
    freshness = cg.gate_freshness(source, state, now=now)
    try:
        equity = float(state.get('eq_mkt') or 0.0)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('canonical state equity is invalid') from exc
    if not math.isfinite(equity):
        raise ValueError('canonical state equity is non-finite')

    age = (now - since) / 3600.0
    return dict(
        name=os.path.basename(source), age=age, fills=len(fills),
        buy=buy, buy_sh=buy_sh, realized=realized, **freshness,
        edge_pct=(realized / (buy + opening_cost) * 100.0
                  if buy + opening_cost > 1e-9 else 0.0),
        opening_shares=opening_shares, opening_cost=opening_cost,
        unit_c=(realized / (buy_sh + opening_shares) * 100.0
                if buy_sh + opening_shares > 1e-9 else 0.0),
        equity=equity, open_cost=inventory['open_cost'],
        open_inventory_shares=inventory['open_inventory_shares'],
        peak_inventory_shares=inventory['peak_inventory_shares'],
        peak_open_cost=inventory['peak_open_cost'],
        settle_lag_hours=float(settle_lag_hours),
        max_inv=inventory['peak_inventory_shares'],
        maxdd=cash_stats['maxdd'], maxdd_basis='realized_cash',
        realized_cash_events=cash_stats['events'], cap=float(cap),
        **coverage)


def _verify_canonical_snapshot(state_path, events_path, *, state_digest,
                               committed_size, event_size, event_digest):
    """Reject a source mutation after the committed snapshot was evaluated."""
    state_raw, _state_stat, current_state_digest = _read_stable_snapshot(
        state_path, 'canonical state')
    if current_state_digest != state_digest:
        raise ValueError('canonical snapshot changed: state hash differs')
    state = pmlib.loads_strict(state_raw.decode('utf-8'))
    if not isinstance(state, dict):
        raise ValueError('canonical state is not an object')
    if state.get('ev_size') != committed_size:
        raise ValueError('canonical snapshot changed: state.ev_size differs')

    event_raw, current_event_stat, current_event_digest = (
        _read_stable_snapshot(events_path, 'canonical event tape'))
    if current_event_stat.st_size != event_size:
        raise ValueError('canonical snapshot changed: event tape size differs')
    if current_event_digest != event_digest:
        raise ValueError('canonical snapshot changed: event tape hash differs')
    if len(event_raw) != committed_size:
        raise ValueError('canonical snapshot changed: ev_size mismatch')


def canonical_gate_status(arm_name, first_quote, state_dir, *, now=None,
                          source_root=None):
    """Recompute the 120h verdict from canonical state/event tape.

    The terminal marker and its text report are deliberately not inputs here.
    They are audit artifacts; this function is the sole pass path used by the
    live boundary.  Missing, stale, malformed, future-dated, or non-canonical
    source data fails closed.  Mark-to-market/recovery text cannot alter the
    formal verdict because the carry gate derives realized cash and drawdown
    from the event tape itself.
    """
    arm = str(arm_name)
    cap = cap_for(arm)
    if cap is None:
        return False, 'canonical gate has no explicit capital cap', None
    try:
        since = _coerce_timestamp(first_quote, 'first quote')
        now_ts = _coerce_timestamp(now, 'now')
    except ValueError as exc:
        return False, f'canonical gate input invalid: {exc}', None
    if now_ts + 1e-9 < since:
        return False, 'canonical gate now precedes the official start', None

    root = os.path.realpath(source_root or ROOT)
    expected = os.path.realpath(os.path.join(root, 'data', arm))
    source = os.path.realpath(
        state_dir if os.path.isabs(str(state_dir))
        else os.path.join(root, str(state_dir)))
    if source != expected:
        return False, 'canonical state directory is not the registered arm', None
    state_path = os.path.join(source, 'state.json')
    events_path = os.path.join(source, 'events.jsonl')
    if not os.path.isfile(state_path):
        return False, f'canonical state is missing: {state_path}', None
    if not os.path.isfile(events_path):
        return False, f'canonical event tape is missing: {events_path}', None

    try:
        import carry_gate as cg
        state_raw, _state_stat, state_digest = _read_stable_snapshot(
            state_path, 'canonical state')
        state = pmlib.loads_strict(state_raw.decode('utf-8'))
        if not isinstance(state, dict):
            raise ValueError('canonical state is not an object')
        committed_size = state.get('ev_size')
        events, event_stat, event_digest = _load_committed_events(
            state, events_path)
        state_after_raw, _state_after_stat, state_after_digest = (
            _read_stable_snapshot(state_path, 'canonical state'))
        state_after = pmlib.loads_strict(state_after_raw.decode('utf-8'))
        if state_after_digest != state_digest or state_after != state:
            raise ValueError('canonical state changed while reading the ledger')
        final_event_stat = os.stat(events_path)
        if (final_event_stat.st_size != event_stat.st_size
                or final_event_stat.st_mtime_ns != event_stat.st_mtime_ns):
            raise ValueError('event ledger changed after commit validation')
        metrics = _canonical_metrics_from_events(
            arm, state, source, events, now=now_ts, since=since, cap=cap,
            settle_lag_hours=settle_lag_hours_for(arm))
        _verify_canonical_snapshot(
            state_path, events_path, state_digest=state_digest,
            committed_size=committed_size, event_size=event_stat.st_size,
            event_digest=event_digest)
    except Exception as exc:
        return (False,
                f'canonical gate source rejected: {type(exc).__name__}: {exc}',
                None)
    if not isinstance(metrics, dict):
        return False, 'canonical gate produced no metrics', None
    if metrics.get('name') != arm:
        return False, 'canonical gate source name does not match the arm', None
    if metrics.get('maxdd_basis') != 'realized_cash':
        return False, 'canonical gate did not use realized-cash drawdown', None
    try:
        actual_cap = float(metrics['cap'])
        actual_lag = float(metrics['settle_lag_hours'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return False, 'canonical gate thresholds are missing', None
    if abs(actual_cap - float(cap)) > 1e-9:
        return False, 'canonical gate capital cap does not match', None
    if abs(actual_lag - settle_lag_hours_for(arm)) > 1e-9:
        return False, 'canonical gate settlement lag does not match', None
    if not metrics.get('fresh'):
        return False, 'canonical gate source is stale or has no fresh clock', None

    row = dict(
        age_h=metrics.get('age'), fills=metrics.get('fills'),
        buy=metrics.get('buy'), edge_pct=metrics.get('edge_pct'),
        unit_c=metrics.get('unit_c'), realized=metrics.get('realized'),
        equity=metrics.get('equity'), max_inv=metrics.get('max_inv'),
        cash_dd=metrics.get('maxdd'), open_cost=metrics.get('open_cost'),
        open_inventory_shares=metrics.get('open_inventory_shares'),
        peak_inventory_shares=metrics.get('peak_inventory_shares'),
        peak_open_cost=metrics.get('peak_open_cost'),
        coverage=metrics.get('coverage'))
    min_unit_c = max(3.83, unit_c_for(arm))
    try:
        verdict = cg.carry_verdict(
            metrics, min_age=120.0, maxdd_frac=0.25, min_cov=0.95,
            min_unit_c=min_unit_c, min_fills=200, min_buy=2000.0)
    except Exception as exc:
        return (False,
                f'canonical gate verdict rejected: {type(exc).__name__}: {exc}',
                None)
    if verdict != 'PASS':
        return False, f'canonical 120h gate: {verdict}', row

    failures = gate_metric_failures(
        row, arm, min_age=120.0, min_unit_c=min_unit_c, min_fills=200,
        min_buy=2000.0, min_cov=0.95, maxdd_frac=0.25, cap=cap)
    if failures:
        return (False,
                'canonical 120h gate metrics fail: ' + ', '.join(failures),
                row)
    return True, '', row


def verdict_from_output(output, arm_name, stage):
    """Return the verdict embedded in the same canonical metric row."""
    row, _error = parse_canonical_gate_row(output, arm_name)
    if row is None or stage != '120h':
        return 'UNDETERMINED'
    verdict = row['verdict']
    if (verdict == 'PASS'
            and any(token.startswith('FAIL:')
                    for token in row['verdict_tokens'][1:])):
        return 'UNDETERMINED'
    if verdict == 'PASS' and gate_metric_failures(
            row, arm_name, cap=cap_for(arm_name)):
        return 'UNDETERMINED'
    return verdict if verdict == 'PASS' or verdict.startswith('FAIL:') else 'UNDETERMINED'


def marker_paths(out_dir, name, stage):
    base = os.path.join(out_dir, f'{name}_{stage}')
    return base + '.done', base + '.fail'


def terminal_marker(out_dir, name, stage):
    done, fail = marker_paths(out_dir, name, stage)
    done_exists, fail_exists = os.path.exists(done), os.path.exists(fail)
    if done_exists and fail_exists:
        raise ValueError(
            f'terminal marker conflict: both PASS and FAIL exist for {name} {stage}')
    if not done_exists and not fail_exists:
        return None
    return done if done_exists else fail


def sha256_file(path):
    """Return the SHA-256 of a gate report, or None if it is unavailable."""
    try:
        h = hashlib.sha256()
        with open(path, 'rb') as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b''):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def marker_metadata(out_dir, name, stage, verdict, output_path, first_quote):
    """Bind a terminal marker to its report and registered gate thresholds."""
    return dict(
        arm=name,
        stage=stage,
        verdict=verdict,
        report_path=output_path,
        first_quote=first_quote,
        report_sha256=sha256_file(output_path),
        unit_c=unit_c_for(name),
        min_age=120.0,
        min_fills=200,
        min_buy=2000,
        min_cov=0.95,
        maxdd_frac=0.25,
        settle_lag_hours=settle_lag_hours_for(name),
        cap=cap_for(name),
    )


def write_terminal_marker(out_dir, name, stage, verdict, output_path, first_quote):
    done, fail = marker_paths(out_dir, name, stage)
    if verdict == 'PASS':
        path = done
    elif verdict.startswith('FAIL:'):
        path = fail
    else:
        raise ValueError(f'not a terminal gate verdict: {verdict!r}')
    base = os.path.join(out_dir, f'{name}_{stage}')
    lock_path = base + '.lock'
    temp_path = path + f'.tmp.{os.getpid()}'
    with open(lock_path, 'a+', encoding='utf-8') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            if os.path.exists(done) or os.path.exists(fail):
                raise ValueError(
                    f'terminal marker already exists; immutable one-shot '
                    f'result for {name} {stage}')
            if verdict == 'PASS' and cap_for(name) is None:
                raise ValueError(
                    f'PASS terminal marker requires an explicit capital cap '
                    f'for {name} {stage}')
            with open(temp_path, 'w', encoding='utf-8') as fh:
                fh.write(f'{verdict}\n{output_path}\n{first_quote}\n')
                fh.write(json.dumps(
                    marker_metadata(out_dir, name, stage, verdict, output_path,
                                    first_quote),
                    sort_keys=True, separators=(',', ':')) + '\n')
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(temp_path, path)
            dir_fd = os.open(os.path.dirname(path) or '.', os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        finally:
            try:
                os.unlink(temp_path)
            except FileNotFoundError:
                pass
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--start-file', default='data/forward_h12/start.json')
    ap.add_argument('--out-dir', default='data/forward_h12/gate')
    ap.add_argument('--now', default=None, help='ISO UTC override (testing)')
    ap.add_argument('--min-age', type=float, default=120.0)
    ap.add_argument('--run', action='store_true')
    ap.add_argument('--no-band', action='store_true',
                    help='skip the per-price-band settlement report')
    a = ap.parse_args(argv)
    start_file = os.path.join(ROOT, a.start_file)
    if not os.path.exists(start_file):
        print(f'no start file yet: {start_file}')
        return 0
    arms, pending = load_arms(start_file)
    now = a.now or dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')
    print('now', now, 'pending', pending)
    print('LIVE AUTHORITY: shadow_h12q200m3c500_8095 (queue1+sticky); '
          'the seven original arms are no-queue upper-bound controls.')
    os.makedirs(os.path.join(ROOT, a.out_dir), exist_ok=True)
    marker_dir = os.path.join(ROOT, a.out_dir)
    rc = 0
    for name, info in sorted(arms.items()):
        first = info.get('first_nonzero_quotes_utc')
        if not first:
            continue
        stages, age = stages_for(first, now, a.min_age)
        print(f'{name}: first={first} age={age:.2f}h due={stages or "none"}')
        for stage in stages:
            try:
                marker = terminal_marker(marker_dir, name, stage)
            except ValueError as exc:
                print(f'  {stage}: {exc}')
                rc = 1
                continue
            if marker:
                print(f'  {stage}: already evaluated ({marker})')
                continue
            unit_c = unit_c_for(name)
            cmd = gate_cmd(f'data/{name}', first, unit_c,
                           settle_lag_hours_for(name))
            print('  ', ' '.join(cmd))
            if not a.run:
                continue
            out = os.path.join(ROOT, a.out_dir, f'{name}_{stage}_{now.replace(":", "").replace("-", "")}.txt')
            with open(out, 'w', encoding='utf-8') as fh:
                p = subprocess.run(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
            if p.returncode != 0:
                print(f'  {stage}: FAILED rc={p.returncode}; see {out}')
                rc = p.returncode or 1
                continue
            if not a.no_band:
                band_json = out.replace('.txt', '_bands.json')
                with open(out, 'a', encoding='utf-8') as fh:
                    fh.write('\n\n=== PRICE BAND REPORT ===\n')
                    bp = subprocess.run(band_cmd(f'data/{name}', first, band_json),
                                        cwd=ROOT, stdout=fh,
                                        stderr=subprocess.STDOUT)
                if bp.returncode != 0:
                    print(f'  {stage}: band report FAILED rc={bp.returncode}; see {out}')
                    rc = bp.returncode or 1
                    continue
            verdict = verdict_from_output(open(out, encoding='utf-8').read(), name, stage)
            if verdict == 'PASS' or verdict.startswith('FAIL:'):
                try:
                    write_terminal_marker(
                        marker_dir, name, stage, verdict, out, first)
                except ValueError as exc:
                    print(f'  {stage}: {exc}')
                    rc = 1
                    continue
                print(f'  {stage}: {verdict}; wrote {out}')
                if verdict != 'PASS':
                    rc = 1
            else:
                print(f'  {stage}: {verdict}; not marking terminal; see {out}')
                rc = 1
    return rc


if __name__ == '__main__':
    sys.exit(main())
