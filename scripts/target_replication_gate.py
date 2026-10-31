#!/usr/bin/env python3
"""30-day research gate for the target-replication paper arm.

This gate is deliberately separate from the production 3.83c carry gate.  It
judges the target-like objective: positive cash, broad event coverage, high
pair completion, meaningful merge recycling, controlled residual/city/event
inventory, and non-negative post-fill markouts.
"""
import argparse
import bisect
import builtins
import datetime as dt
import hashlib
import heapq
import json
import math
import os
import re
import secrets
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import types

CITY_RE = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')
PURCHASE_EVS = ('fill', 'complete', 'complete_naked')
REDUCTION_EVS = ('merge', 'flatten', 'flatten_naked', 'settle')
QUOTE_AUDIT_EV = 'quote_audit'
QUOTE_AUDIT_GENESIS_SHA256 = hashlib.sha256(b'').hexdigest()
KNOWN_EVS = frozenset(PURCHASE_EVS + REDUCTION_EVS)
MARKOUT_HORIZONS = (600, 3600)
MARKOUT_SLACK = 600
TERMINAL_REPORT_SCHEMA_VERSION = 1
TERMINAL_REPORT_KIND = 'target_replication_terminal_evaluation_v1'
START_RECORD_SCHEMA_VERSION = 1
START_RECORD_KIND = 'target_replication_start_v1'
POSITION_RECONCILIATION_TOLERANCE = 1e-6
MAX_START_SKEW_SECONDS = 300.0
HEARTBEAT_CUTOFF_TOLERANCE = 1.0
MIN_COVERAGE_EVIDENCE_FRACTION = 0.25
EVENT_TOLERANCE = 1e-6
EVENT_VALUE_TOLERANCE = 1e-4
SETTLEMENT_TOLERANCE = 1e-9
SETTLEMENT_VALUE_TOLERANCE = 1e-9
MIN_PURCHASE_PRICE = 0.001
MIN_PURCHASE_SIZE = 1e-6
MARKER_THREAD_LOCK = threading.Lock()
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_HARD_LIMITS = dict(
    total_exposure_usd=500.0,
    residual_peak_usd=100.0,
    city_cost_usd=100.0,
    city_date_event_cost_usd=20.0,
    pair_completion_max_cost=1.0,
    fresh_yes_initiation=False,
    max_quotes=200,
)

DEFAULT_THRESHOLDS = dict(
    min_age_days=30.0,
    min_fills=500,
    min_realized_events=100,
    min_coverage=0.95,
    max_cash_dd_fraction=0.25,
    max_top_event_profit_share=0.25,
    min_positive_days=20,
    min_pair_completion=0.50,
    min_merge_share=0.15,
    max_residual_cost_usd=100.0,
    max_city_cost_usd=100.0,
    max_event_cost_usd=20.0,
    min_markout_10m_median=0.0,
    min_markout_1h_median=-0.005,
    min_markout_coverage=0.80,
    max_heartbeat_gap_seconds=300.0,
    settle_lag_hours=72.0,
)

ACTIVE_PREREG_STATUSES = frozenset({
    'PREREGISTERED_NOT_STARTED',
    'PREREGISTERED',
    'ACTIVE',
    'RUNNING',
    'FROZEN',
})

REQUIRED_PREREG_CODE = (
    'scripts/target_replication_gate.py',
    'scripts/adverse_selection.py',
    'scripts/shadow.py',
    'scripts/combined_shadow.py',
    'scripts/quote_engine.py',
    'scripts/watchdog.py',
    'scripts/book_tape.py',
    'scripts/carry_gate.py',
    'scripts/pmlib.py',
    'scripts/asset_index.py',
    'scripts/weather.py',
)
MARKOUT_CODE_SOURCES = (
    ('scripts/pmlib.py', 'pmlib'),
    ('scripts/book_tape.py', 'book_tape'),
    ('scripts/adverse_selection.py', 'adverse_selection'),
)
_TRUSTED_STDLIB_MODULES = {
    'argparse': argparse,
    'bisect': bisect,
    'datetime': dt,
    'hashlib': hashlib,
    'heapq': heapq,
    'json': json,
    'math': math,
    'os': os,
    're': re,
    'secrets': secrets,
    'subprocess': subprocess,
    'sys': sys,
    'time': time,
}
PREREG_ARM_ENTRYPOINTS = (
    'scripts/combined_shadow.py',
    'scripts/shadow.py',
)

# Every research/risk override accepted by combined_shadow.py that can alter
# what the formal arm trades or how much it risks.  Values are checked against
# the state config (and hard_limits for portfolio caps) before evaluation.
ARGV_RISK_BINDINGS = {
    '--max-exposure': ('hard', 'total_exposure_usd', 'number'),
    '--max-event': ('hard', 'city_date_event_cost_usd', 'number'),
    '--max-city': ('hard', 'city_cost_usd', 'number'),
    '--max-residual': ('hard', 'residual_peak_usd', 'number'),
    '--max-quotes': ('hard', 'max_quotes', 'int'),
    '--books-file': ('config', ('books_file',), 'path'),
    '--empty-books-file': ('config', ('empty_books_file',), 'path'),
    '--prints-files': ('config', ('prints_files',), 'csv'),
    '--combined-min-edge': ('config', ('combined', 'min_edge'), 'number'),
    '--q-size': ('config', ('q_size',), 'number'),
    '--q-base-size': ('config', ('q_base_size',), 'number'),
    '--q-fav-size': ('config', ('q_fav_size',), 'number'),
    '--q-fav-size-min': ('config', ('q_fav_size_min',), 'number'),
    '--q-tail-size': ('config', ('q_tail_size',), 'number'),
    '--q-tail-size-min': ('config', ('q_tail_size_min',), 'number'),
    '--q-premium-size': ('config', ('q_premium_size',), 'number'),
    '--q-premium-size-min': ('config', ('q_premium_size_min',), 'number'),
    '--q-max-leg': ('config', ('q_max_leg',), 'number'),
    '--q-min-leg': ('config', ('q_min_leg',), 'number'),
    '--q-min-hours': ('config', ('q_min_hours',), 'number'),
    '--q-max-hours': ('config', ('q_max_hours',), 'number'),
    '--q-pair-min-edge': ('config', ('q', 'pair_complete_min_edge'), 'number'),
    '--low-size': ('config', ('low_size',), 'number'),
    '--low-min-edge': ('config', ('low_min_edge',), 'number'),
    '--low-min-leg': ('config', ('low_min_leg',), 'number'),
    '--low-max-leg': ('config', ('low_max_leg',), 'number'),
    '--low-pair-min-edge': ('config', ('low', 'pair_complete_min_edge'), 'number'),
    '--low-pair-min-hold-hours': ('config',
                                   ('low', 'pair_complete_min_hold_hours'), 'number'),
    '--low-hedge-max-no': ('config', ('low', 'hedge_yes_max_no'), 'number'),
    '--low-continuation-max-no': ('config',
                                  ('low', 'no_continuation_max_no'), 'number'),
    '--low-continuation-size': ('config', ('low', 'no_continuation_size'), 'number'),
    '--yes-size': ('config', ('yes', 'size'), 'number'),
    '--yes-min-leg': ('config', ('yes', 'min_leg_price'), 'number'),
    '--yes-max-leg': ('config', ('yes', 'max_leg_price'), 'number'),
    '--yes-min-edge': ('config', ('yes', 'min_edge'), 'number'),
    '--yes-min-hours': ('config', ('yes', 'min_hours_to_end'), 'number'),
    '--yes-max-hours': ('config', ('yes', 'max_hours_to_end'), 'number'),
    '--yes-improve': ('config', ('yes', 'improve'), 'int'),
    '--yes-pair-min-edge': ('config', ('yes', 'pair_complete_min_edge'), 'number'),
    '--q-improve': ('config', ('q', 'improve'), 'int'),
    '--low-improve': ('config', ('low', 'improve'), 'int'),
    '--queue-mult': ('config', ('queue_mult',), 'number'),
    '--settle-fetch-cycles': ('config', ('settle_fetch_cycles',), 'int'),
    '--book-keep': ('config', ('book_keep',), 'number'),
    '--cycle': ('config', ('cycle',), 'int'),
    '--q-single-leg': ('config', ('q', 'allow_single_leg_init'), 'bool'),
    '--q-no-only': ('config', ('q', 'min_yes_mid'), 'no_only'),
    '--q-pair-at-cap': ('config', ('q', 'pair_complete_at_cap'), 'bool'),
    '--low-single-leg': ('config', ('low', 'allow_single_leg_init'), 'bool'),
    '--low-no-only': ('config', ('low', 'min_yes_mid'), 'no_only'),
    '--low-pair-at-cap': ('config', ('low', 'pair_complete_at_cap'), 'bool'),
    '--low-pair-only': ('config', ('low', 'pair_completion_only'), 'bool'),
    '--low-no-continuation': ('config', ('low', 'no_continuation'), 'bool'),
    '--low-no-pair-completion': ('config', ('low', 'no_pair_completion'), 'bool'),
    '--yes-sleeve': ('config', ('yes', 'enabled'), 'bool'),
    '--yes-pair-at-cap': ('config', ('yes', 'pair_complete_at_cap'), 'bool'),
    '--sleeve-priority': ('config', ('sleeve_priority',), 'text'),
    '--no-weather-gate': ('config', ('weather_gate',), 'inverse_bool'),
}


# Operational defaults of combined_shadow.py.  A frozen arm must spell out
# every override that differs from these defaults; otherwise a later code
# change or a different prefixed entrypoint could silently loosen the arm.
ARGV_RISK_DEFAULTS = {
    '--max-exposure': 7500.0,
    '--max-event': 500.0,
    '--max-city': None,
    '--max-residual': None,
    '--max-quotes': 300,
    '--books-file': None,
    '--empty-books-file': None,
    '--prints-files': None,
    '--combined-min-edge': 0.02,
    '--q-size': 200.0,
    '--q-base-size': 200.0,
    '--q-fav-size': 200.0,
    '--q-fav-size-min': 0.80,
    '--q-tail-size': 0.0,
    '--q-tail-size-min': 0.0,
    '--q-premium-size': 67.0,
    '--q-premium-size-min': 0.90,
    '--q-max-leg': 0.95,
    '--q-min-leg': 0.80,
    '--q-min-hours': 3.0,
    '--q-max-hours': 12.0,
    '--q-pair-min-edge': None,
    '--low-size': 100.0,
    '--low-min-edge': 0.02,
    '--low-min-leg': 0.80,
    '--low-max-leg': 0.85,
    '--low-pair-min-edge': None,
    '--low-pair-min-hold-hours': None,
    '--low-hedge-max-no': None,
    '--low-continuation-max-no': None,
    '--low-continuation-size': None,
    '--yes-size': 5.0,
    '--yes-min-leg': 0.10,
    '--yes-max-leg': 0.20,
    '--yes-min-edge': 0.01,
    '--yes-min-hours': 3.0,
    '--yes-max-hours': 12.0,
    '--yes-improve': 0,
    '--yes-pair-min-edge': None,
    '--q-improve': 0,
    '--low-improve': 0,
    '--queue-mult': 1.0,
    '--settle-fetch-cycles': 40,
    '--cycle': 30,
    '--book-keep': 300.0,
}
ALWAYS_REQUIRED_RISK_ARGV = frozenset({
    '--max-exposure', '--max-event', '--max-city', '--max-residual',
    '--max-quotes',
})
FLAG_RISK_KINDS = frozenset({'bool', 'no_only', 'inverse_bool'})
ALLOWED_NONRISK_ARGV = frozenset({
    '--state-dir', '--dump-config', '--minutes',
})
_MISSING = object()


def _finite(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _finite_number(value, label, *, minimum=None, maximum=None):
    if isinstance(value, bool):
        raise ValueError(f'{label} must be numeric')
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{label} must be numeric') from exc
    if not math.isfinite(number):
        raise ValueError(f'{label} must be finite')
    if minimum is not None and number < minimum:
        raise ValueError(f'{label} is below its minimum')
    if maximum is not None and number > maximum:
        raise ValueError(f'{label} is above its maximum')
    return number


def _positive_int(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f'{label} must be a positive integer')
    return value


def _default_hard_limits(cap=500.0):
    out = dict(DEFAULT_HARD_LIMITS)
    out['total_exposure_usd'] = float(cap)
    return out


def _validate_hard_limits(limits, cap=None):
    if limits is None:
        limits = _default_hard_limits(DEFAULT_HARD_LIMITS['total_exposure_usd']
                                      if cap is None else cap)
    if not isinstance(limits, dict):
        raise ValueError('pre-registered hard_limits must be an object')
    required = (
        'total_exposure_usd', 'residual_peak_usd', 'city_cost_usd',
        'city_date_event_cost_usd', 'pair_completion_max_cost',
        'fresh_yes_initiation', 'max_quotes',
    )
    missing = [key for key in required if key not in limits]
    if missing:
        raise ValueError(f'pre-registered hard_limits missing {missing[0]}')
    out = {}
    for key in required[:5]:
        out[key] = _finite_number(limits[key], f'hard_limits.{key}',
                                  minimum=0.0)
    if out['total_exposure_usd'] <= 0:
        raise ValueError('hard_limits.total_exposure_usd must be positive')
    if not 0 < out['pair_completion_max_cost'] <= 1.0:
        raise ValueError('hard_limits.pair_completion_max_cost must be in (0, 1]')
    fresh = limits['fresh_yes_initiation']
    if not isinstance(fresh, bool) or fresh is not False:
        raise ValueError('hard_limits.fresh_yes_initiation must be false')
    out['fresh_yes_initiation'] = fresh
    out['max_quotes'] = _positive_int(
        limits['max_quotes'], 'hard_limits.max_quotes')
    ceilings = {
        'total_exposure_usd': 500.0,
        'residual_peak_usd': 100.0,
        'city_cost_usd': 100.0,
        'city_date_event_cost_usd': 20.0,
        'max_quotes': 200,
    }
    for key, ceiling in ceilings.items():
        if out[key] > ceiling + (0 if key == 'max_quotes' else 1e-9):
            raise ValueError(
                f'hard_limits.{key} may not exceed the frozen safety limit {ceiling}')
    return out


def _validate_thresholds(thresholds):
    if thresholds is None:
        return dict(DEFAULT_THRESHOLDS)
    if not isinstance(thresholds, dict):
        raise ValueError('pre-registered gate_thresholds must be an object')
    out = {}
    for key, default in DEFAULT_THRESHOLDS.items():
        if key not in thresholds:
            raise ValueError(f'pre-registered gate_thresholds missing {key}')
        minimum = 0.0
        maximum = None
        if key in ('min_fills', 'min_realized_events', 'min_positive_days'):
            out[key] = _positive_int(thresholds[key], f'gate_thresholds.{key}')
            continue
        if key in ('min_coverage', 'max_cash_dd_fraction',
                   'max_top_event_profit_share', 'min_pair_completion',
                   'min_merge_share', 'min_markout_coverage'):
            maximum = 1.0
        if key in ('min_markout_1h_median',):
            minimum = -1.0
            maximum = 1.0
        elif key in ('min_markout_10m_median',):
            minimum = -1.0
            maximum = 1.0
        out[key] = _finite_number(
            thresholds[key], f'gate_thresholds.{key}',
            minimum=minimum, maximum=maximum)
    floors = {
        'min_age_days': 30.0,
        'min_fills': 500,
        'min_realized_events': 100,
        'min_coverage': 0.95,
        'min_positive_days': 20,
        'min_pair_completion': 0.50,
        'min_merge_share': 0.15,
        'min_markout_10m_median': 0.0,
        'min_markout_1h_median': -0.005,
        'min_markout_coverage': 0.80,
    }
    ceilings = {
        'max_cash_dd_fraction': 0.25,
        'max_top_event_profit_share': 0.25,
        'max_residual_cost_usd': 100.0,
        'max_city_cost_usd': 100.0,
        'max_event_cost_usd': 20.0,
        'max_heartbeat_gap_seconds': 300.0,
        'settle_lag_hours': 72.0,
    }
    for key, floor in floors.items():
        if out[key] < floor - 1e-9:
            raise ValueError(
                f'gate_thresholds.{key} may not be looser than {floor}')
    for key, ceiling in ceilings.items():
        if out[key] > ceiling + 1e-9:
            raise ValueError(
                f'gate_thresholds.{key} may not be looser than {ceiling}')
    if out['max_heartbeat_gap_seconds'] <= 0:
        raise ValueError('gate_thresholds.max_heartbeat_gap_seconds must be positive')
    if out['settle_lag_hours'] < 0:
        raise ValueError('gate_thresholds.settle_lag_hours must be non-negative')
    return out


def _config_limit(config, paths, default, label, *, integer=False,
                  required=False):
    values = []
    for path in paths:
        value = config
        present = True
        for key in path:
            if not isinstance(value, dict) or key not in value:
                present = False
                break
            value = value[key]
        if not present:
            continue
        if value is None:
            continue
        if integer:
            values.append(_positive_int(value, label))
        else:
            values.append(_finite_number(value, label, minimum=0.0))
    if not values:
        if required:
            raise ValueError(f'{label} is missing from state config')
        return default
    # The loosest sleeve is the effective hard limit.  Taking the first (or
    # tightest) value lets a nested sleeve silently bypass the prereg cap.
    return max(values)


def _number(event, key, index, *, minimum=None, maximum=None,
            positive=False):
    raw = event.get(key)
    if isinstance(raw, bool):
        raise ValueError(f'event {index} {event.get("ev")} has invalid {key}')
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f'event {index} {event.get("ev")} has invalid {key}') from exc
    if not math.isfinite(value):
        raise ValueError(f'event {index} {event.get("ev")} has non-finite {key}')
    if positive and value <= 0:
        raise ValueError(f'event {index} {event.get("ev")} has non-positive {key}')
    if minimum is not None and value < minimum:
        raise ValueError(f'event {index} {event.get("ev")} has invalid {key}')
    if maximum is not None and value > maximum:
        raise ValueError(f'event {index} {event.get("ev")} has invalid {key}')
    return value


def _event_metadata(event, index, require_metadata):
    slug = event.get('slug')
    end = event.get('end')
    if not require_metadata:
        if slug is not None and (not isinstance(slug, str) or not slug):
            raise ValueError(f'event {index} has invalid slug')
        if end is not None and carry_gate.epoch_iso(end) is None:
            raise ValueError(f'event {index} has invalid end')
        return slug, end
    if not isinstance(slug, str) or not slug:
        raise ValueError(f'event {index} is missing slug metadata')
    if not isinstance(end, str) or carry_gate.epoch_iso(end) is None:
        raise ValueError(f'event {index} is missing end metadata')
    return slug, end


def _resolution_sha256(cond, resolution_yes, resolution_no, source, end=None,
                       raw_market_sha256=None):
    payload = dict(
        cond=cond, yes=bool(resolution_yes), no=bool(resolution_no),
        source=source, closed=True, endDate=end,
        tokens=[dict(outcome='yes', winner=bool(resolution_yes)),
                dict(outcome='no', winner=bool(resolution_no))])
    if raw_market_sha256 is not None:
        payload['raw_market_sha256'] = raw_market_sha256
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':'),
                     allow_nan=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _raw_market_end(raw):
    for key in ('endDate', 'end_date', 'endDateIso', 'end_date_iso'):
        value = raw.get(key)
        if value is not None:
            return value
    return None


def _raw_market_tokens(raw):
    tokens = raw.get('tokens')
    if not isinstance(tokens, list):
        raise ValueError('settle raw market tokens are missing')
    winners = {}
    for token in tokens:
        if not isinstance(token, dict):
            raise ValueError('settle raw market token is invalid')
        outcome = str(token.get('outcome') or '').lower()
        if outcome not in ('yes', 'no') or outcome in winners:
            raise ValueError('settle raw market token outcomes are invalid')
        if not isinstance(token.get('winner'), bool):
            raise ValueError('settle raw market token winner is invalid')
        winners[outcome] = token['winner']
    if set(winners) != {'yes', 'no'} or winners['yes'] == winners['no']:
        raise ValueError('settle raw market has no definite winner')
    return winners


def _validate_resolution_raw(raw, raw_sha256, cond, resolution_yes,
                             resolution_no, end):
    if not isinstance(raw, dict):
        raise ValueError('settle raw market provenance is missing')
    if (not isinstance(raw_sha256, str)
            or not re.fullmatch(r'[0-9a-f]{64}', raw_sha256)):
        raise ValueError('settle raw market hash is invalid')
    try:
        actual = carry_gate.pmlib.canonical_json_sha256(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('settle raw market provenance is not finite JSON') from exc
    if actual != raw_sha256:
        raise ValueError('settle raw market hash mismatch')
    if raw.get('closed') is not True:
        raise ValueError('settle raw market is not closed')
    raw_cond = raw.get('conditionId', raw.get('condition_id'))
    if not isinstance(raw_cond, str) or raw_cond != cond:
        raise ValueError('settle raw market condition mismatch')
    winners = _raw_market_tokens(raw)
    if winners != {'yes': resolution_yes, 'no': resolution_no}:
        raise ValueError('settle raw market winner mismatch')
    raw_end = _raw_market_end(raw)
    if not isinstance(raw_end, str) or raw_end != end:
        raise ValueError('settle raw market end does not match event end')


def _quote_audit_record_sha256(event):
    payload = {key: value for key, value in event.items()
               if key != 'record_sha256'}
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':'),
                     allow_nan=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _validate_quote_audit_event(event, index):
    if not isinstance(event, dict) or event.get('ev') != QUOTE_AUDIT_EV:
        raise ValueError(f'quote audit event {index} is invalid')
    _ledger_event_ts(event, index)
    if (isinstance(event.get('version'), bool)
            or not isinstance(event.get('version'), int)
            or event.get('version') != 1):
        raise ValueError(f'event {index} quote_audit version is invalid')
    _positive_int(event.get('cycle'), f'event {index} quote_audit cycle')
    peak_quotes = event.get('peak_quotes')
    if (isinstance(peak_quotes, bool) or not isinstance(peak_quotes, int)
            or peak_quotes < 0):
        raise ValueError(f'event {index} quote_audit peak_quotes is invalid')
    for key in ('peak_quoted_cost', 'peak_open_exposure',
                'peak_residual_exposure', 'peak_city_cost',
                'peak_event_cost'):
        _number(event, key, index, minimum=0.0)
    previous = event.get('prev_sha256')
    if previous is not None and (
            not isinstance(previous, str)
            or not re.fullmatch(r'[0-9a-f]{64}', previous)):
        raise ValueError(f'event {index} quote_audit previous hash is invalid')
    if event.get('record_sha256') != _quote_audit_record_sha256(event):
        raise ValueError(f'event {index} quote_audit record hash mismatch')
    return event


def _validate_event(event, index, require_metadata=True):
    if not isinstance(event, dict):
        raise ValueError(f'event {index} is not an object')
    typ = event.get('ev')
    if typ not in KNOWN_EVS:
        raise ValueError(f'event {index} has unknown ev {typ!r}')
    ts = _ledger_event_ts(event, index)
    cond = event.get('cond')
    if not isinstance(cond, str) or not cond:
        raise ValueError(f'event {index} {typ} has no conditionId')
    slug, end = _event_metadata(event, index, require_metadata)
    if typ in PURCHASE_EVS:
        if event.get('leg') not in ('yes', 'no'):
            raise ValueError(f'event {index} {typ} has an invalid leg')
        _number(event, 'size', index, minimum=MIN_PURCHASE_SIZE)
        _number(event, 'price', index, minimum=MIN_PURCHASE_PRICE,
                maximum=1.0)
        if event.get('print_ts') is None:
            raise ValueError(f'event {index} {typ} is missing print_ts')
        print_ts = _number(event, 'print_ts', index, positive=True)
        if print_ts > ts + EVENT_TOLERANCE:
            raise ValueError(
                f'event {index} {typ} print_ts is after booking ts')
        if end is not None:
            end_epoch = carry_gate.epoch_iso(end)
            if end_epoch is not None and end_epoch < ts - EVENT_TOLERANCE:
                raise ValueError(
                    f'event {index} {typ} end precedes booking ts')
    elif typ == 'merge':
        _number(event, 'size', index, positive=True)
        _number(event, 'gain', index)
        for key in ('yes_avg', 'no_avg'):
            if event.get(key) is not None:
                _number(event, key, index, minimum=0.0, maximum=1.0)
    elif typ in ('flatten', 'flatten_naked'):
        if event.get('leg') not in ('yes', 'no'):
            raise ValueError(f'event {index} {typ} has an invalid leg')
        _number(event, 'size', index, positive=True)
        _number(event, 'price', index, minimum=0.0, maximum=1.0)
        _number(event, 'avg', index, minimum=0.0, maximum=1.0)
        _number(event, 'pnl', index)
    elif typ == 'settle':
        if end is not None:
            end_epoch = carry_gate.epoch_iso(end)
            if end_epoch is None or end_epoch > ts + EVENT_TOLERANCE:
                raise ValueError(f'event {index} settle precedes market end')
        yes = _number(event, 'yes', index, minimum=0.0)
        no = _number(event, 'no', index, minimum=0.0)
        payout = _number(event, 'payout', index, minimum=0.0)
        _number(event, 'pnl', index)
        if yes <= 0 and no <= 0:
            raise ValueError(f'event {index} settle has no settled quantity')
        winner = event.get('winner')
        resolution_yes = event.get('resolution_yes')
        resolution_no = event.get('resolution_no')
        if (winner not in ('yes', 'no')
                or not isinstance(resolution_yes, bool)
                or not isinstance(resolution_no, bool)
                or resolution_yes == resolution_no
                or winner != ('yes' if resolution_yes else 'no')):
            raise ValueError(f'event {index} settle resolution is invalid')
        source = event.get('resolution_source')
        if source != 'polymarket_clob_markets':
            raise ValueError(f'event {index} settle resolution source is invalid')
        raw = event.get('resolution_raw_market')
        raw_sha256 = event.get('resolution_raw_market_sha256')
        _validate_resolution_raw(
            raw, raw_sha256, cond, resolution_yes, resolution_no, end)
        if event.get('resolution_provenance') != 'clob_market_response':
            raise ValueError(f'event {index} settle provenance is invalid')
        resolution_hash = event.get('resolution_sha256')
        expected_hash = _resolution_sha256(
            cond, resolution_yes, resolution_no, source, end=end,
            raw_market_sha256=raw_sha256)
        if resolution_hash != expected_hash:
            raise ValueError(f'event {index} settle resolution hash mismatch')
        expected_tokens = [
            dict(outcome='yes', winner=resolution_yes),
            dict(outcome='no', winner=resolution_no)]
        if event.get('resolution_tokens') != expected_tokens:
            raise ValueError(f'event {index} settle resolution tokens mismatch')
        expected_payout = yes if winner == 'yes' else no
        if abs(payout - expected_payout) > SETTLEMENT_TOLERANCE:
            raise ValueError(f'event {index} settle payout does not match winner')
        if payout > max(yes, no) + SETTLEMENT_TOLERANCE:
            raise ValueError(f'event {index} settle payout exceeds settled quantity')
    return event


def validate_ledger_events(events, require_metadata=True):
    """Validate every row, including rows beyond the evaluation cutoff."""
    try:
        iterator = enumerate(events)
    except TypeError as exc:
        raise ValueError('events must be iterable') from exc
    out = []
    for index, event in iterator:
        out.append(_validate_event(event, index, require_metadata))
    return out


def _ledger_event_ts(event, index):
    """Booking timestamp for a ledger event; never a market print time."""
    if not isinstance(event, dict):
        raise ValueError(f'event {index} is not an object')
    raw = event.get('ts')
    if isinstance(raw, bool):
        raise ValueError(f'event {index} has an invalid timestamp')
    try:
        ts = float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'event {index} has an invalid timestamp') from exc
    if not math.isfinite(ts) or ts <= 0:
        raise ValueError(f'event {index} has an invalid timestamp')
    return ts


def _event_order_key(event, index):
    """Deterministic intra-second order: purchases before reductions.

    Ledger timestamps have one-second resolution.  The writer may emit a
    purchase and a reduction in either order within that second, but reductions
    must be replayed against the purchases from that same second.  NO purchases
    are ordered before YES purchases so a same-second pair is not mistaken for
    a fresh YES initiation.
    """
    typ = event.get('ev')
    kind = 0 if typ in PURCHASE_EVS else {
        'merge': 1, 'flatten': 2, 'flatten_naked': 2, 'settle': 3,
    }.get(typ, 4)
    leg = 0 if event.get('leg') == 'no' else 1
    return (_ledger_event_ts(event, index), kind, leg, index)


def _order_same_second(events):
    """Repair only the same-second reductions that need later purchases.

    Ledger row order is authoritative unless a reduction is impossible against
    all inventory available up to that row.  In that case we may move a prefix
    of later same-second purchases in front of the reduction, preserving their
    relative order.  We never move purchases across an intervening reduction:
    doing so can turn a real reduction-before-purchase fresh-YES initiation
    into a synthetic pair.  If the needed purchases are separated from the
    reduction by another reduction, fail closed instead of guessing.
    """
    inventories = {}
    out = []
    batches = []
    for event in events:
        ts = _ledger_event_ts(event, -1)
        if not batches or batches[-1][0] != ts:
            batches.append((ts, []))
        batches[-1][1].append(event)

    def inventory(cond):
        return inventories.setdefault(cond, {'yes': 0.0, 'no': 0.0})

    def apply_purchase(event):
        cond = event.get('cond')
        leg = event.get('leg')
        size = float(event.get('size'))
        row = inventory(cond)
        row[leg] += size

    def apply_reduction(event):
        typ = event.get('ev')
        row = inventory(event.get('cond'))
        if typ == 'merge':
            size = float(event.get('size'))
            row['yes'] = max(0.0, row['yes'] - size)
            row['no'] = max(0.0, row['no'] - size)
        elif typ in ('flatten', 'flatten_naked'):
            leg = event.get('leg')
            row[leg] = max(0.0, row[leg] - float(event.get('size')))
        elif typ == 'settle':
            row['yes'] = row['no'] = 0.0

    def satisfied(event, row):
        typ = event.get('ev')
        if typ == 'merge':
            size = float(event.get('size'))
            return size <= min(row['yes'], row['no']) + EVENT_TOLERANCE
        if typ in ('flatten', 'flatten_naked'):
            return float(event.get('size')) <= row[event.get('leg')] + EVENT_TOLERANCE
        if typ == 'settle':
            yes = float(event.get('yes'))
            no = float(event.get('no'))
            return (abs(yes - row['yes']) <= EVENT_TOLERANCE
                    and abs(no - row['no']) <= EVENT_TOLERANCE)
        return True

    def trial(row, purchases):
        yes, no = row['yes'], row['no']
        for purchase in purchases:
            if purchase.get('leg') == 'yes':
                yes += float(purchase.get('size'))
            else:
                no += float(purchase.get('size'))
        return {'yes': yes, 'no': no}

    for _ts, batch in batches:
        pending = list(batch)
        while pending:
            event = pending.pop(0)
            typ = event.get('ev')
            if typ in PURCHASE_EVS:
                apply_purchase(event)
                out.append(event)
                continue
            if typ not in REDUCTION_EVS:
                out.append(event)
                continue
            row = inventory(event.get('cond'))
            if satisfied(event, row):
                apply_reduction(event)
                out.append(event)
                continue

            # A reduction before its same-second purchases is repairable only
            # while the prefix to the satisfying purchases contains no other
            # reduction.  Move the whole purchase prefix to preserve purchase
            # order and never cross an earlier backing-changing reduction.
            selected = None
            purchases = []
            for index, later in enumerate(pending):
                if later.get('ev') in REDUCTION_EVS:
                    break
                if later.get('ev') in PURCHASE_EVS:
                    purchases.append(later)
                    if satisfied(event, trial(row, purchases)):
                        selected = index
                        break
            if selected is None:
                raise ValueError(
                    f'same-second {typ} cannot be ordered without crossing '
                    'an intervening reduction')

            moved = [later for later in pending[:selected + 1]
                     if later.get('ev') in PURCHASE_EVS]
            pending = [later for index, later in enumerate(pending)
                       if index > selected or later.get('ev') in REDUCTION_EVS
                       or later.get('ev') == QUOTE_AUDIT_EV]
            # The expression above keeps intervening reductions and quote
            # audits, and drops every moved purchase from its old position.
            for purchase in moved:
                apply_purchase(purchase)
                out.append(purchase)
            if not satisfied(event, inventory(event.get('cond'))):
                raise ValueError(
                    f'same-second {typ} remains impossible after moving purchases')
            apply_reduction(event)
            out.append(event)
    return out


def _ledger_events_until(events, cutoff, require_metadata=True):
    """Return events by booking time through ``cutoff``, in ledger order."""
    try:
        cutoff = float(cutoff)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('cutoff must be numeric') from exc
    if not math.isfinite(cutoff) or cutoff < 0:
        raise ValueError('cutoff must be finite and >= 0')
    validated = validate_ledger_events(events, require_metadata=require_metadata)
    rows = []
    for index, event in enumerate(validated):
        ts = _ledger_event_ts(event, index)
        if ts <= cutoff:
            rows.append((ts, index, event))
    rows.sort(key=lambda row: (row[0], row[1]))
    return _order_same_second([event for _ts, _index, event in rows])


def _ledger_events_since(events, since, require_metadata=True):
    try:
        since = float(since)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('since must be numeric') from exc
    if not math.isfinite(since) or since < 0:
        raise ValueError('since must be finite and >= 0')
    validated = validate_ledger_events(events, require_metadata=require_metadata)
    return [event for index, event in enumerate(validated)
            if _ledger_event_ts(event, index) >= since]


def continuity_stats(path, since, until, max_gap_seconds=300.0,
                     reject_after_until=False):
    """Check that heartbeat observations cover [since, until] without a gap."""
    since = _finite_number(since, 'since', minimum=0.0)
    until = _finite_number(until, 'until', minimum=0.0)
    max_gap_seconds = _finite_number(
        max_gap_seconds, 'max_gap_seconds', minimum=0.0)
    empty_window = until < since
    rows = []
    errors = []
    digest = None
    if os.path.exists(path):
        try:
            with open(path, 'rb') as fh:
                raw = fh.read()
            digest = hashlib.sha256(raw).hexdigest()
            if raw and not raw.endswith(b'\n'):
                errors.append('missing final newline')
            try:
                text = raw.decode('utf-8')
            except UnicodeDecodeError as exc:
                raise ValueError('heartbeat file is not UTF-8') from exc
            for lineno, line in enumerate(text.splitlines(), 1):
                if not line.strip():
                    continue
                try:
                    row = carry_gate.pmlib.loads_strict(line)
                    if not isinstance(row, dict):
                        raise ValueError('heartbeat row is not an object')
                    raw_ts = row.get('ts')
                    if isinstance(raw_ts, bool):
                        raise ValueError('boolean heartbeat timestamp')
                    ts = float(raw_ts)
                except (AttributeError, TypeError, ValueError, OverflowError):
                    errors.append(f'line {lineno}')
                    continue
                if not math.isfinite(ts):
                    errors.append(f'line {lineno}')
                    continue
                if ts > until + HEARTBEAT_CUTOFF_TOLERANCE:
                    if reject_after_until:
                        errors.append(
                            f'line {lineno}: timestamp after cutoff')
                    continue
                if ts >= since - max_gap_seconds and ts <= until:
                    rows.append(ts)
        except (OSError, ValueError) as exc:
            errors.append(f'{type(exc).__name__}: {exc}')
    else:
        errors.append('heartbeat file missing')
    rows = sorted(set(rows))
    if not rows:
        return dict(
            continuity_ok=empty_window and not errors, heartbeat_samples=0,
            first_ts=None, last_ts=None, max_gap_seconds=None,
            observed_span_fraction=(1.0 if empty_window and not errors else 0.0),
            continuity_errors=errors,
            heartbeat_path=os.path.abspath(path),
            heartbeat_sha256=digest,
        )
    first, last = rows[0], rows[-1]
    gaps = [max(0.0, first - since)]
    gaps.extend(b - a for a, b in zip(rows, rows[1:]))
    gaps.append(max(0.0, until - last))
    largest = max(gaps, default=0.0)
    span = max(0.0, until - since)
    observed = max(0.0, min(until, last) - max(since, first))
    ok = (not errors and largest <= max_gap_seconds + 1e-9
          and first <= since + max_gap_seconds + 1e-9
          and last >= until - max_gap_seconds - 1e-9)
    return dict(
        continuity_ok=ok, heartbeat_samples=len(rows),
        first_ts=first, last_ts=last,
        max_gap_seconds=round(largest, 6),
        observed_span_fraction=(observed / span if span > 0 else 0.0),
        continuity_errors=errors,
        heartbeat_path=os.path.abspath(path),
        heartbeat_sha256=digest,
    )


def target_verdict(d, min_age_days=30.0, min_fills=500,
                   min_events=100, min_cov=0.95, max_dd_frac=0.25,
                   max_top_event=0.25, min_pos_days=20,
                   min_pair_completion=0.50, min_merge_share=0.15,
                   max_residual_cost=100.0, max_city_cost=100.0,
                   max_event_cost=20.0, min_markout_10m=0.0,
                   min_markout_1h=-0.005, min_markout_coverage=0.80,
                   *, thresholds=None, hard_limits=None):
    try:
        if thresholds is None:
            explicit = dict(DEFAULT_THRESHOLDS)
            explicit.update(
                min_age_days=min_age_days, min_fills=min_fills,
                min_realized_events=min_events, min_coverage=min_cov,
                max_cash_dd_fraction=max_dd_frac,
                max_top_event_profit_share=max_top_event,
                min_positive_days=min_pos_days,
                min_pair_completion=min_pair_completion,
                min_merge_share=min_merge_share,
                max_residual_cost_usd=max_residual_cost,
                max_city_cost_usd=max_city_cost,
                max_event_cost_usd=max_event_cost,
                min_markout_10m_median=min_markout_10m,
                min_markout_1h_median=min_markout_1h,
                min_markout_coverage=min_markout_coverage)
            gate = _validate_thresholds(explicit)
        else:
            gate = _validate_thresholds(thresholds)
        limits = _validate_hard_limits(hard_limits, d.get('cap'))
    except ValueError:
        return 'FAIL:data'
    min_age_days = gate['min_age_days']
    min_fills = gate['min_fills']
    min_events = gate['min_realized_events']
    min_cov = gate['min_coverage']
    max_dd_frac = gate['max_cash_dd_fraction']
    max_top_event = gate['max_top_event_profit_share']
    min_pos_days = gate['min_positive_days']
    min_pair_completion = gate['min_pair_completion']
    min_merge_share = gate['min_merge_share']
    max_residual_cost = gate['max_residual_cost_usd']
    max_city_cost = gate['max_city_cost_usd']
    max_event_cost = gate['max_event_cost_usd']
    min_markout_10m = gate['min_markout_10m_median']
    min_markout_1h = gate['min_markout_1h_median']
    min_markout_coverage = gate['min_markout_coverage']
    if isinstance(d.get('age_days'), bool) or not _finite(d.get('age_days')):
        return 'FAIL:data'
    age_days = float(d['age_days'])
    if age_days < 0:
        return 'FAIL:data'
    if not d.get('window_complete', False):
        if age_days < float(min_age_days):
            return f'WAIT ({age_days:.1f}/{float(min_age_days):.0f}d)'
        return 'WAIT (fixed window incomplete)'
    if not d.get('continuity_ok', False):
        return 'FAIL:continuity'
    required = (
        'fills', 'realized_events', 'coverage', 'settled_cost',
        'due_open_cost', 'future_open_cost', 'coverage_evidence_cost',
        'coverage_evidence_ok', 'coverage_available', 'realized',
        'maxdd', 'cap', 'top_event_profit_share', 'pos_days',
        'pair_completion', 'merge_share', 'residual_cost', 'residual_peak',
        'open_cost', 'open_cost_peak', 'configured_max_exposure',
        'configured_max_quotes',
        'configured_max_residual', 'max_pair_cost', 'pair_cost_violations',
        'audited_peak_quotes', 'audited_peak_open_exposure',
        'audited_peak_residual', 'audited_peak_city_cost',
        'audited_peak_event_cost', 'audited_peak_quoted_cost',
        'fresh_yes_initiations', 'unbacked_completions', 'max_city_cost',
        'max_city_cost_peak', 'max_event_cost', 'max_event_cost_peak',
        'markout_10m_median', 'markout_1h_median',
        'markout_10m_coverage', 'markout_1h_coverage',
    )
    if not all(key in d and _finite(d[key]) for key in required):
        return 'FAIL:data'
    if not all(isinstance(d.get(key), bool) for key in (
            'continuity_ok', 'window_complete', 'coverage_available',
            'coverage_evidence_ok')):
        return 'FAIL:data'
    nonnegative_counts = (
        'fills', 'realized_events', 'pos_days', 'pair_cost_violations',
        'fresh_yes_initiations', 'unbacked_completions',
        'configured_max_quotes', 'audited_peak_quotes',
    )
    for key in nonnegative_counts:
        if (isinstance(d[key], bool) or not isinstance(d[key], int)
                or d[key] < 0):
            return 'FAIL:data'
    nonnegative_numbers = (
        'settled_cost', 'due_open_cost', 'future_open_cost',
        'coverage_evidence_cost', 'maxdd', 'open_cost', 'open_cost_peak',
        'configured_max_exposure', 'configured_max_residual',
        'residual_cost', 'residual_peak', 'audited_peak_open_exposure',
        'audited_peak_residual', 'audited_peak_city_cost',
        'audited_peak_event_cost', 'audited_peak_quoted_cost',
        'max_city_cost', 'max_city_cost_peak', 'max_event_cost',
        'max_event_cost_peak',
        'max_pair_cost',
    )
    if any(float(d[key]) < 0 for key in nonnegative_numbers):
        return 'FAIL:data'
    unit_intervals = (
        'coverage', 'top_event_profit_share', 'pair_completion',
        'merge_share', 'markout_10m_coverage', 'markout_1h_coverage',
    )
    if any(not 0.0 <= float(d[key]) <= 1.0 for key in unit_intervals):
        return 'FAIL:data'
    if any(not -1.0 <= float(d[key]) <= 1.0 for key in (
            'markout_10m_median', 'markout_1h_median')):
        return 'FAIL:data'
    numeric_fields = (
        nonnegative_counts + nonnegative_numbers + unit_intervals
        + ('markout_10m_median', 'markout_1h_median', 'age_days',
           'realized', 'cap'))
    if any(isinstance(d[key], bool) for key in numeric_fields):
        return 'FAIL:data'
    cap = float(d['cap'])
    if cap <= 0:
        return 'FAIL:data'
    if cap > float(limits['total_exposure_usd']) + 1e-9:
        return 'FAIL:data'
    coverage_evidence = float(d['coverage_evidence_cost'])
    settled_due = float(d['settled_cost']) + float(d['due_open_cost'])
    if (not math.isfinite(settled_due)
            or abs(coverage_evidence - settled_due) > max(
                1e-9, abs(settled_due) * 1e-9)):
        return 'FAIL:data'
    evidence_ok = (
        coverage_evidence + 1e-9 >= cap * MIN_COVERAGE_EVIDENCE_FRACTION)
    if d['coverage_evidence_ok'] is not evidence_ok:
        return 'FAIL:data'
    coverage_available = settled_due > 1e-9
    if d['coverage_available'] is not coverage_available:
        return 'FAIL:data'
    expected_coverage = (
        float(d['settled_cost']) / settled_due if coverage_available else 0.0)
    if abs(float(d['coverage']) - expected_coverage) > max(
            1e-9, abs(expected_coverage) * 1e-9):
        return 'FAIL:data'
    failed = []
    if (float(d['settled_cost']) < 0 or float(d['due_open_cost']) < 0
            or float(d['settled_cost']) + float(d['due_open_cost']) <= 1e-9):
        failed.append('data')
    if age_days < float(min_age_days) - 1e-6:
        failed.append('age')
    if int(d['fills']) < int(min_fills):
        failed.append('fills')
    if int(d['realized_events']) < int(min_events):
        failed.append('events')
    if float(d['coverage']) < float(min_cov):
        failed.append('cov')
    if (coverage_evidence + 1e-9 < cap * MIN_COVERAGE_EVIDENCE_FRACTION
            or not d['coverage_evidence_ok']):
        failed.append('cov')
    if float(d['realized']) <= 0:
        failed.append('real')
    if float(d['maxdd']) >= cap * float(max_dd_frac):
        failed.append('dd')
    if float(d['top_event_profit_share']) > float(max_top_event):
        failed.append('event')
    if int(d['pos_days']) < int(min_pos_days):
        failed.append('days')
    if float(d['pair_completion']) < float(min_pair_completion):
        failed.append('pair')
    if float(d['merge_share']) < float(min_merge_share):
        failed.append('merge')
    residual_limit = min(float(max_residual_cost),
                         float(limits['residual_peak_usd']))
    if max(float(d['residual_cost']), float(d['residual_peak'])) > residual_limit:
        failed.append('residual')
    if max(float(d['max_city_cost']), float(d['max_city_cost_peak'])) > min(
            float(max_city_cost), float(limits['city_cost_usd'])):
        failed.append('city')
    if max(float(d['max_event_cost']), float(d['max_event_cost_peak'])) > min(
            float(max_event_cost), float(limits['city_date_event_cost_usd'])):
        failed.append('exposure')
    if float(d['markout_10m_median']) < float(min_markout_10m):
        failed.append('markout10')
    if float(d['markout_1h_median']) < float(min_markout_1h):
        failed.append('markout1h')
    if float(d['markout_10m_coverage']) < float(min_markout_coverage):
        failed.append('markout10cov')
    if float(d['markout_1h_coverage']) < float(min_markout_coverage):
        failed.append('markout1hcov')
    exposure_limit = min(cap, float(limits['total_exposure_usd']))
    if max(float(d['open_cost']), float(d['open_cost_peak'])) > exposure_limit:
        failed.append('limits')
    if float(d['configured_max_exposure']) > exposure_limit:
        failed.append('limits')
    if int(d['configured_max_quotes']) > int(limits['max_quotes']):
        failed.append('limits')
    if int(d['audited_peak_quotes']) > int(limits['max_quotes']):
        failed.append('limits')
    if float(d['audited_peak_open_exposure']) > exposure_limit:
        failed.append('limits')
    if float(d['audited_peak_residual']) > float(
            limits['residual_peak_usd']):
        failed.append('limits')
    if float(d['audited_peak_city_cost']) > float(limits['city_cost_usd']):
        failed.append('limits')
    if float(d['audited_peak_event_cost']) > float(
            limits['city_date_event_cost_usd']):
        failed.append('limits')
    if float(d['audited_peak_quoted_cost']) > exposure_limit + 1e-9:
        failed.append('quoted')
    if float(d['configured_max_residual']) > float(
            limits['residual_peak_usd']):
        failed.append('limits')
    if (float(d['max_pair_cost']) > float(
            limits['pair_completion_max_cost']) + 1e-9
            or int(d['pair_cost_violations']) > 0):
        failed.append('limits')
    if int(d['fresh_yes_initiations']) > 0:
        failed.append('limits')
    if int(d['unbacked_completions']) > 0:
        failed.append('limits')
    return 'PASS' if not failed else 'FAIL:' + ''.join(failed)


def pair_completion_stats(events):
    fills = [e for e in events if e.get('ev') in PURCHASE_EVS]
    by_cond = {}
    fill_shares = 0.0
    merge_shares = 0.0
    for event in fills:
        cond = event.get('cond')
        leg = event.get('leg')
        size = float(event.get('size'))
        if not math.isfinite(size) or size <= 0:
            raise ValueError('purchase event has invalid size')
        if not isinstance(cond, str) or not cond or leg not in ('yes', 'no'):
            raise ValueError('purchase event has invalid cond/leg')
        by_cond.setdefault(cond, set()).add(leg)
        fill_shares += size
    for event in events:
        if event.get('ev') != 'merge':
            continue
        size = float(event.get('size'))
        if not math.isfinite(size) or size <= 0:
            raise ValueError('merge event has invalid size')
        merge_shares += size
    paired = sum(legs == {'yes', 'no'} for legs in by_cond.values())
    return dict(
        conditions=len(by_cond),
        paired_conditions=paired,
        pair_completion=(paired / len(by_cond) if by_cond else 0.0),
        merge_shares=merge_shares,
        fill_shares=fill_shares,
        merge_share=(merge_shares / fill_shares if fill_shares > 0 else 0.0),
    )


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _read_bytes_once(path, label):
    with open(path, 'rb') as fh:
        raw = fh.read()
    return raw, hashlib.sha256(raw).hexdigest()


def _load_json_file_once(path, label):
    raw, digest = _read_bytes_once(path, label)
    try:
        text = raw.decode('utf-8')
        payload = carry_gate.pmlib.loads_strict(text)
    except (UnicodeDecodeError, ValueError, TypeError) as exc:
        raise ValueError(f'{label} is invalid JSON') from exc
    return payload, digest


def config_sha256(config):
    raw = json.dumps(config, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _same_number(actual, expected, label):
    try:
        actual = float(actual)
        expected = float(expected)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'prereg {label} does not match evaluation') from exc
    if (not math.isfinite(actual) or not math.isfinite(expected)
            or abs(actual - expected) > 1e-9):
        raise ValueError(f'prereg {label} does not match evaluation')


def _argv_state_dir(argv):
    if not isinstance(argv, list) or not argv or any(
            not isinstance(item, str) or not item for item in argv):
        raise ValueError('prereg argv must be a non-empty list of strings')
    values = []
    for index, item in enumerate(argv):
        if item == '--state-dir':
            if index + 1 >= len(argv) or argv[index + 1].startswith('--'):
                raise ValueError('prereg argv --state-dir has no value')
            values.append(argv[index + 1])
        elif item.startswith('--state-dir='):
            values.append(item.split('=', 1)[1])
    if len(values) != 1 or not values[0]:
        raise ValueError('prereg argv must bind exactly one --state-dir')
    if len(argv) < 2:
        raise ValueError('prereg argv must include an arm entrypoint in argv[1]')
    candidate = argv[1]
    candidate = candidate if os.path.isabs(candidate) else os.path.join(
        REPO_ROOT, candidate)
    candidate = os.path.realpath(candidate)
    recognized = {
        os.path.realpath(os.path.join(REPO_ROOT, entrypoint))
        for entrypoint in PREREG_ARM_ENTRYPOINTS}
    if candidate not in recognized:
        raise ValueError('prereg argv[1] is not a recognized arm entrypoint')
    return values[0]


def _argv_option(argv, name):
    values = []
    for index, item in enumerate(argv):
        if item == name:
            if index + 1 >= len(argv) or argv[index + 1].startswith('--'):
                raise ValueError(f'prereg argv {name} has no value')
            values.append(argv[index + 1])
        elif item.startswith(name + '='):
            values.append(item.split('=', 1)[1])
    if len(values) != 1 or not values[0]:
        raise ValueError(f'prereg argv must bind exactly one {name}')
    return values[0]


def _argv_risk_values(argv):
    """Parse present risk overrides, rejecting duplicate/ambiguous forms."""
    if not isinstance(argv, list) or not argv:
        raise ValueError('prereg argv must be a non-empty list')
    out = {}
    index = 0
    while index < len(argv):
        token = argv[index]
        if not isinstance(token, str) or not token.startswith('--'):
            index += 1
            continue
        name, equals, inline = token.partition('=')
        if name not in ARGV_RISK_BINDINGS:
            if name not in ALLOWED_NONRISK_ARGV:
                raise ValueError(f'unknown risk-affecting argv option {name}')
            index += 1
            continue
        if name in out:
            raise ValueError(f'prereg argv binds {name} more than once')
        kind = ARGV_RISK_BINDINGS[name][2]
        if kind in FLAG_RISK_KINDS:
            if equals:
                raise ValueError(
                    f'prereg argv boolean {name} has an ambiguous inline value')
            if (index + 1 < len(argv)
                    and not str(argv[index + 1]).startswith('--')):
                raise ValueError(
                    f'prereg argv boolean {name} has an ambiguous trailing value')
            value = True
        elif equals:
            value = inline
        else:
            if index + 1 >= len(argv) or str(argv[index + 1]).startswith('--'):
                raise ValueError(f'prereg argv {name} has no value')
            value = argv[index + 1]
            index += 1
        out[name] = value
        index += 1
    return out


def _binding_expected(name, config, hard_limits):
    source, path, _kind = ARGV_RISK_BINDINGS[name]
    if source == 'hard':
        return hard_limits.get(path), True
    expected = config
    for key in path:
        if not isinstance(expected, dict) or key not in expected:
            return None, False
        expected = expected[key]
    return expected, True


def _binding_required(name, config, hard_limits):
    if name in ALWAYS_REQUIRED_RISK_ARGV:
        return True
    expected, present = _binding_expected(name, config, hard_limits)
    if not present or expected is None:
        return False
    source, path, kind = ARGV_RISK_BINDINGS[name]
    if source == 'config' and path and path[0] == 'yes':
        yes_cfg = config.get('yes') if isinstance(config, dict) else None
        if not isinstance(yes_cfg, dict) or not yes_cfg.get('enabled'):
            if name != '--yes-sleeve':
                return False
    if kind == 'bool':
        return bool(expected)
    if kind == 'no_only':
        return float(expected) >= 1.0 - 1e-9
    if kind == 'inverse_bool':
        return not bool(expected)
    default = ARGV_RISK_DEFAULTS.get(name, _MISSING)
    if default is _MISSING:
        return True
    if default is None:
        return expected is not None
    if kind == 'number':
        return abs(float(expected) - float(default)) > 1e-9
    if kind == 'int':
        return int(expected) != int(default)
    if kind == 'text':
        return str(expected) != str(default)
    return False


def _verify_q_size_alias(value, config):
    seen = 0
    for path in (('q_size',), ('q_base_size',)):
        expected = config
        present = True
        for key in path:
            if not isinstance(expected, dict) or key not in expected:
                present = False
                break
            expected = expected[key]
        if not present:
            continue
        seen += 1
        _same_number(value, expected, f'argv --q-size vs {path[-1]}')
    if not seen:
        raise ValueError(
            'prereg argv --q-size has no emitted q_size/q_base_size config')


def _verify_argv_risk_bindings(argv, config, hard_limits):
    """Bind every risk-bearing arm argument to the preregistered state config."""
    values = _argv_risk_values(argv)
    for key, default in (('low_min_hours', 24.0), ('low_max_hours', 48.0)):
        if not isinstance(config, dict) or key not in config:
            continue
        if abs(float(config[key]) - default) > 1e-9:
            raise ValueError(
                f'state config {key} differs from fixed arm default but has '
                'no accepted argv binding')
    required = {
        name for name in ARGV_RISK_BINDINGS
        if _binding_required(name, config, hard_limits)}
    if '--q-size' in values:
        _verify_q_size_alias(values['--q-size'], config)
        required.discard('--q-base-size')
        q_fav = config.get('q_fav_size') if isinstance(config, dict) else None
        if (q_fav is not None
                and abs(float(q_fav) - float(values['--q-size'])) <= 1e-9):
            required.discard('--q-fav-size')
    missing = sorted(required - set(values))
    if missing:
        raise ValueError(
            f'prereg argv is missing required risk binding {missing[0]}')
    for name, value in values.items():
        if name == '--q-size':
            continue
        expected, present = _binding_expected(name, config, hard_limits)
        if not present:
            raise ValueError(f'prereg argv {name} has no matching config value')
        if expected is None:
            raise ValueError(f'prereg argv {name} has no matching config value')
        _source, _path, kind = ARGV_RISK_BINDINGS[name]
        if kind == 'number':
            _same_number(value, expected, f'argv {name}')
        elif kind == 'int':
            if isinstance(value, bool):
                raise ValueError(f'prereg argv {name} must be an integer')
            try:
                actual = int(str(value))
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f'prereg argv {name} must be an integer') from exc
            if actual != int(expected):
                raise ValueError(f'prereg argv {name} does not match config')
        elif kind == 'bool':
            actual = value is True
            if actual is not bool(expected):
                raise ValueError(f'prereg argv {name} does not match config')
        elif kind == 'no_only':
            actual = value is True
            expected = float(expected) >= 1.0 - 1e-9
            if actual != expected:
                raise ValueError(f'prereg argv {name} does not match config')
        elif kind == 'inverse_bool':
            actual = value is True
            if actual == bool(expected):
                raise ValueError(f'prereg argv {name} does not match config')
        elif kind == 'text':
            if str(value) != str(expected):
                raise ValueError(f'prereg argv {name} does not match config')
        elif kind == 'path':
            if (not isinstance(value, str) or not value
                    or os.path.realpath(os.path.abspath(value))
                    != os.path.realpath(os.path.abspath(str(expected)))):
                raise ValueError(f'prereg argv {name} does not match config')
        elif kind == 'csv':
            if not isinstance(expected, list):
                raise ValueError(f'prereg argv {name} config is not a list')
            actual = [item.strip() for item in str(value).split(',') if item.strip()]
            if actual != [str(item) for item in expected]:
                raise ValueError(f'prereg argv {name} does not match config')
        else:  # pragma: no cover - constant table is validated by tests
            raise ValueError(f'prereg argv {name} has an unsupported binding')


def _code_hash_path(relative):
    if not isinstance(relative, str) or not relative or os.path.isabs(relative):
        raise ValueError('prereg code hash path is invalid')
    full = os.path.realpath(os.path.join(REPO_ROOT, relative))
    root = os.path.realpath(REPO_ROOT)
    try:
        inside = os.path.commonpath((root, full)) == root
    except ValueError:
        inside = False
    if not inside or full == root:
        raise ValueError('prereg code hash path escapes the repository')
    return full


def _parse_iso_epoch(value, label):
    if not isinstance(value, str) or not value:
        raise ValueError(f'{label} is missing')
    epoch = carry_gate.epoch_iso(value)
    if epoch is None or not math.isfinite(float(epoch)):
        raise ValueError(f'{label} is invalid')
    return float(epoch)


def _resolve_start_record_path(prereg_path, value):
    if not isinstance(value, str) or not value:
        raise ValueError('prereg start record path is missing')
    path = (os.path.abspath(value) if os.path.isabs(value)
            else os.path.abspath(os.path.join(
                os.path.dirname(os.path.abspath(prereg_path)), value)))
    if not re.fullmatch(r'P2_START.*\.json', os.path.basename(path)):
        raise ValueError('prereg start record filename is invalid')
    if not os.path.isfile(path):
        raise ValueError('prereg start record is missing')
    return path


def _load_start_record(prereg_path, prereg, *, expected_prereg_sha256):
    if (not isinstance(expected_prereg_sha256, str)
            or not re.fullmatch(r'[0-9a-f]{64}', expected_prereg_sha256)):
        raise ValueError('prereg start record expected prereg hash is invalid')
    start_path = _resolve_start_record_path(
        prereg_path, prereg.get('start_record'))
    try:
        start, start_sha256 = _load_json_file_once(
            start_path, 'prereg start record')
    except (OSError, ValueError) as exc:
        raise ValueError(f'prereg start record is invalid: {exc}') from exc
    if not isinstance(start, dict):
        raise ValueError('prereg start record is not an object')
    if (isinstance(start.get('schema_version'), bool)
            or start.get('schema_version') != START_RECORD_SCHEMA_VERSION):
        raise ValueError('prereg start record schema is invalid')
    if start.get('kind') != START_RECORD_KIND:
        raise ValueError('prereg start record kind is invalid')
    recorded_prereg_sha256 = start.get('prereg_sha256')
    if (not isinstance(recorded_prereg_sha256, str)
            or not re.fullmatch(r'[0-9a-f]{64}', recorded_prereg_sha256)
            or recorded_prereg_sha256 != expected_prereg_sha256):
        raise ValueError(
            'prereg start record prereg hash does not match expected prereg')
    if start.get('initial_positions_empty') is not True:
        raise ValueError(
            'prereg start record initial_positions_empty must be true')
    preregistered_at = prereg.get('preregistered_at')
    preregistered_epoch = _parse_iso_epoch(
        preregistered_at, 'prereg preregistered_at')
    started_utc = start.get('started_utc')
    started_epoch = _parse_iso_epoch(
        started_utc, 'prereg start record started_utc')
    record_preregistered_at = start.get('preregistered_at')
    if record_preregistered_at != preregistered_at:
        raise ValueError(
            'prereg start record preregistered_at does not match prereg')
    return dict(
        path=start_path,
        data=start,
        sha256=start_sha256,
        prereg_sha256=expected_prereg_sha256,
        preregistered_at=preregistered_at,
        preregistered_epoch=preregistered_epoch,
        started_utc=started_utc,
        started_epoch=started_epoch,
    )


def _verify_prereg_start_evidence(prereg_path, prereg, state_dir, config,
                                  since_epoch, deadline_epoch,
                                  expected_prereg_sha256,
                                  expected_start_record_path=None,
                                  expected_start_record_sha256=None):
    evidence = _load_start_record(
        prereg_path, prereg,
        expected_prereg_sha256=expected_prereg_sha256)
    start = evidence['data']
    if expected_start_record_path is not None:
        expected_start_path = os.path.realpath(os.path.abspath(
            expected_start_record_path))
        if os.path.realpath(evidence['path']) != expected_start_path:
            raise ValueError('prereg start record path does not match evidence')
    if expected_start_record_sha256 is not None:
        if (not isinstance(expected_start_record_sha256, str)
                or not re.fullmatch(
                    r'[0-9a-f]{64}', expected_start_record_sha256)
                or evidence['sha256'] != expected_start_record_sha256):
            raise ValueError(
                'prereg start record hash does not match evidence')
    if start.get('name') != prereg.get('name'):
        raise ValueError('prereg start record name does not match prereg')
    if str(start.get('since') or '') != str(prereg.get('since') or ''):
        raise ValueError('prereg start record since does not match prereg')
    if str(start.get('deadline') or '') != str(prereg.get('deadline') or ''):
        raise ValueError('prereg start record deadline does not match prereg')
    if abs(evidence['started_epoch'] - since_epoch) > 1e-9:
        raise ValueError('prereg start time does not match study since')
    if (evidence['preregistered_epoch'] > evidence['started_epoch'] + 1e-9
            or evidence['preregistered_epoch'] > since_epoch + 1e-9):
        raise ValueError('preregistered_at must be before study since')
    if evidence['started_epoch'] > since_epoch + 1e-9:
        raise ValueError('prereg start time is after study since')

    prereg_sha256 = expected_prereg_sha256
    declared_prereg = start.get('prereg')
    if not isinstance(declared_prereg, str) or not declared_prereg:
        raise ValueError('prereg start record prereg path is missing')
    candidates = [os.path.abspath(declared_prereg)] if os.path.isabs(
        declared_prereg) else [
            os.path.abspath(os.path.join(REPO_ROOT, declared_prereg)),
            os.path.abspath(os.path.join(
                os.path.dirname(evidence['path']), declared_prereg)),
        ]
    expected_prereg = os.path.realpath(os.path.abspath(prereg_path))
    if not any(os.path.realpath(candidate) == expected_prereg
               for candidate in candidates):
        raise ValueError('prereg start record prereg path mismatch')

    declared_state = start.get('state_dir')
    if not isinstance(declared_state, str) or not declared_state:
        raise ValueError('prereg start record state_dir is missing')
    declared_state_full = (os.path.abspath(declared_state)
                           if os.path.isabs(declared_state)
                           else os.path.abspath(os.path.join(
                               REPO_ROOT, declared_state)))
    if os.path.realpath(declared_state_full) != os.path.realpath(
            os.path.abspath(state_dir)):
        raise ValueError('prereg start record state_dir mismatch')
    if start.get('state_config_sha256') != config_sha256(config):
        raise ValueError('prereg start record state config hash mismatch')

    prereg_mtime = os.stat(prereg_path).st_mtime
    start_mtime = os.stat(evidence['path']).st_mtime
    if prereg_mtime > since_epoch + 1e-9:
        raise ValueError('prereg file timing is after study since')
    if start_mtime > since_epoch + 1e-9:
        raise ValueError('prereg start record file timing is after study since')
    if prereg_mtime > start_mtime + 1e-9:
        raise ValueError('prereg file timing is after the start record')
    if evidence['preregistered_epoch'] > prereg_mtime + 1e-6:
        raise ValueError('preregistered_at is after prereg file timing')
    if evidence['started_epoch'] > deadline_epoch + 1e-9:
        raise ValueError('prereg start time is after deadline')
    evidence.update(
        prereg_sha256=prereg_sha256,
        prereg_mtime=prereg_mtime,
        start_mtime=start_mtime,
    )
    return evidence


def verify_prereg(prereg_path, state_dir, since, deadline, gate_path=None,
                  evaluation=None, enforce_state_location=None,
                  expected_prereg_sha256=None, expected_state_sha256=None,
                  expected_start_record_path=None,
                  expected_start_record_sha256=None):
    """Bind this evaluator and paper state config to a frozen preregistration."""
    prereg, prereg_sha256 = _load_json_file_once(prereg_path, 'prereg')
    if (expected_prereg_sha256 is not None
            and prereg_sha256 != expected_prereg_sha256):
        raise ValueError('prereg hash does not match verified evidence')
    if not isinstance(prereg, dict):
        raise ValueError('prereg is not an object')
    gate_path = gate_path or os.path.abspath(__file__)
    expected_gate = str(prereg.get('gate_sha256') or '')
    actual_gate = file_sha256(gate_path)
    if not expected_gate or expected_gate != actual_gate:
        raise ValueError(f'gate hash mismatch: expected {expected_gate} got {actual_gate}')
    state_path = os.path.join(state_dir, 'state.json')
    state, state_sha256 = _load_json_file_once(state_path, 'state.json')
    if (expected_state_sha256 is not None
            and state_sha256 != expected_state_sha256):
        raise ValueError('state hash does not match verified evidence')
    config = state.get('config') if isinstance(state, dict) else None
    if not isinstance(config, dict):
        raise ValueError('state config is missing')
    expected_config = str(prereg.get('state_config_sha256') or '')
    actual_config = config_sha256(config)
    if not expected_config or expected_config != actual_config:
        raise ValueError(
            f'state config hash mismatch: expected {expected_config} got {actual_config}')
    prereg_config = prereg.get('config')
    if not isinstance(prereg_config, dict):
        raise ValueError('prereg config is missing')
    if config_sha256(prereg_config) != actual_config:
        raise ValueError('prereg config does not match state config')
    if str(prereg.get('since') or '') != str(since):
        raise ValueError('prereg since does not match --since')
    if str(prereg.get('deadline') or '') != str(deadline):
        raise ValueError('prereg deadline does not match --deadline')
    prereg_name = prereg.get('name')
    if (not isinstance(prereg_name, str) or not prereg_name
            or prereg_name != os.path.basename(os.path.normpath(state_dir))):
        raise ValueError('prereg name does not match state directory')

    if evaluation is None:
        raise ValueError('formal prereg verification requires evaluation inputs')
    if enforce_state_location is None:
        enforce_state_location = True
    if enforce_state_location:
        actual_state = os.path.realpath(os.path.abspath(state_dir))
        expected_state = os.path.realpath(os.path.join(
            REPO_ROOT, 'data', prereg_name))
        if actual_state != expected_state:
            raise ValueError('state directory is outside the preregistered data path')

    status = prereg.get('status')
    if not isinstance(status, str) or status not in ACTIVE_PREREG_STATUSES:
        raise ValueError(f'prereg status is not active: {status!r}')

    try:
        since_epoch = carry_gate.epoch_iso(str(prereg['since']))
        deadline_epoch = carry_gate.epoch_iso(str(prereg['deadline']))
    except KeyError as exc:
        raise ValueError('prereg window is incomplete') from exc
    if since_epoch is None or deadline_epoch is None or deadline_epoch <= since_epoch:
        raise ValueError('prereg window timestamps are invalid')
    computed_days = (deadline_epoch - since_epoch) / 86400.0
    window_days = _finite_number(
        prereg.get('window_days'), 'prereg window_days', minimum=0.0)
    if (abs(window_days - 30.0) > 1e-9
            or abs(window_days - computed_days) > 1e-9):
        raise ValueError('prereg window_days must bind the exact 30-day window')

    code_hashes = prereg.get('code_sha256')
    if not isinstance(code_hashes, dict) or not code_hashes:
        raise ValueError('prereg code hash manifest is missing')
    required_code = set(REQUIRED_PREREG_CODE)
    if not required_code.issubset(code_hashes):
        raise ValueError('prereg code hash manifest is incomplete')
    for relative, expected in code_hashes.items():
        if not isinstance(expected, str) or not re.fullmatch(
                r'[0-9a-f]{64}', expected):
            raise ValueError('prereg code hash is malformed')
        full = _code_hash_path(relative)
        if not os.path.isfile(full):
            raise ValueError(f'prereg code hash file is missing: {relative}')
        actual = file_sha256(full)
        if actual != expected:
            raise ValueError(
                f'prereg code hash mismatch for {relative}: expected {expected} got {actual}')
    loaded_hashes = {
        'scripts/carry_gate.py': getattr(
            carry_gate, '__source_sha256__', None),
        'scripts/pmlib.py': getattr(
            carry_gate.pmlib, '__source_sha256__', None),
    }
    for relative, loaded in loaded_hashes.items():
        if loaded != code_hashes[relative]:
            raise ValueError(
                f'prereg loaded code hash mismatch for {relative}: '
                f'expected {code_hashes[relative]} got {loaded}')

    argv_state = _argv_state_dir(prereg.get('argv'))
    argv_state_abs = os.path.realpath(
        argv_state if os.path.isabs(argv_state)
        else os.path.join(REPO_ROOT, argv_state))
    expected_state_abs = os.path.realpath(os.path.join(
        REPO_ROOT, 'data', os.path.basename(os.path.normpath(state_dir))))
    if argv_state_abs != expected_state_abs:
        raise ValueError('prereg argv state directory does not match evaluation')
    if prereg.get('argv_shell') != shlex.join(prereg['argv']):
        raise ValueError('prereg argv_shell does not match argv')

    if 'hard_limits' not in prereg:
        raise ValueError('prereg hard limit metadata is missing')
    if 'gate_thresholds' not in prereg:
        raise ValueError('prereg threshold metadata is missing')
    if 'hard_limits' not in evaluation:
        raise ValueError('evaluation hard limit metadata is missing')
    if 'gate_thresholds' not in evaluation:
        raise ValueError('evaluation threshold metadata is missing')
    if not isinstance(prereg.get('hard_limits'), dict):
        raise ValueError('prereg hard limit metadata is invalid')
    if not isinstance(prereg.get('gate_thresholds'), dict):
        raise ValueError('prereg threshold metadata is invalid')
    if not isinstance(evaluation.get('hard_limits'), dict):
        raise ValueError('evaluation hard limit metadata is invalid')
    if not isinstance(evaluation.get('gate_thresholds'), dict):
        raise ValueError('evaluation threshold metadata is invalid')
    try:
        prereg_limits = _validate_hard_limits(prereg.get('hard_limits'))
    except ValueError as exc:
        raise ValueError(f'prereg hard limit metadata is invalid: {exc}') from exc
    eval_limits = _validate_hard_limits(evaluation.get('hard_limits'))
    for key in prereg_limits:
        if prereg_limits[key] != eval_limits[key]:
            raise ValueError(f'prereg hard limit {key} does not match evaluation')
    argv_exposure = _finite_number(_argv_option(
        prereg['argv'], '--max-exposure'), 'argv --max-exposure',
        minimum=0.0)
    _same_number(argv_exposure, prereg_limits['total_exposure_usd'],
                 'argv max exposure')
    raw_argv_quotes = _argv_option(prereg['argv'], '--max-quotes')
    if not re.fullmatch(r'[1-9][0-9]*', raw_argv_quotes):
        raise ValueError('prereg argv --max-quotes must be a positive integer')
    argv_quotes = int(raw_argv_quotes)
    if argv_quotes != prereg_limits['max_quotes']:
        raise ValueError('prereg argv max quotes does not match hard limits')
    _verify_argv_risk_bindings(prereg['argv'], prereg_config, prereg_limits)

    try:
        prereg_thresholds = _validate_thresholds(prereg.get('gate_thresholds'))
    except ValueError as exc:
        raise ValueError(f'prereg threshold metadata is invalid: {exc}') from exc
    eval_thresholds = _validate_thresholds(evaluation.get('gate_thresholds'))
    for key in prereg_thresholds:
        if abs(prereg_thresholds[key] - eval_thresholds[key]) > 1e-9:
            raise ValueError(f'prereg threshold {key} does not match evaluation')

    labels = {'min_markout_coverage': 'markout coverage'}
    for key in ('cap', 'settle_lag_hours', 'max_gap_seconds',
                'min_markout_coverage'):
        if key not in prereg:
            raise ValueError(f'prereg {key} is missing')
        _same_number(prereg[key], evaluation.get(key), labels.get(key, key))
    cap = _finite_number(prereg['cap'], 'prereg cap', minimum=0.0)
    if cap <= 0 or cap > prereg_limits['total_exposure_usd'] + 1e-9:
        raise ValueError('prereg cap exceeds the total exposure hard limit')
    _same_number(prereg_thresholds['max_heartbeat_gap_seconds'],
                 evaluation.get('max_gap_seconds'), 'heartbeat gap threshold')
    _same_number(prereg_thresholds['settle_lag_hours'],
                 evaluation.get('settle_lag_hours'), 'settle lag threshold')
    _same_number(prereg_thresholds['min_markout_coverage'],
                 evaluation.get('min_markout_coverage'),
                 'markout coverage threshold')

    heartbeat_path = prereg.get('heartbeat_path')
    eval_heartbeat = evaluation.get('heartbeat_path')
    if not isinstance(heartbeat_path, str) or not heartbeat_path:
        raise ValueError('prereg heartbeat path is missing')
    heartbeat_abs = os.path.realpath(os.path.abspath(heartbeat_path))
    try:
        heartbeat_inside = os.path.commonpath(
            (os.path.realpath(REPO_ROOT), heartbeat_abs)) == os.path.realpath(REPO_ROOT)
    except ValueError:
        heartbeat_inside = False
    if not heartbeat_inside:
        raise ValueError('prereg heartbeat path is outside the repository')
    if (not isinstance(eval_heartbeat, str) or not eval_heartbeat
            or heartbeat_abs
            != os.path.realpath(os.path.abspath(eval_heartbeat))):
        raise ValueError('prereg heartbeat path does not match evaluation')

    quote_path = prereg.get('quote_audit_path')
    eval_quote_path = evaluation.get('quote_audit_path')
    if not isinstance(quote_path, str) or not quote_path:
        raise ValueError('prereg quote audit path is missing')
    quote_abs = os.path.realpath(os.path.abspath(quote_path))
    try:
        quote_inside = os.path.commonpath(
            (os.path.realpath(REPO_ROOT), quote_abs)) == os.path.realpath(REPO_ROOT)
    except ValueError:
        quote_inside = False
    if not quote_inside:
        raise ValueError('prereg quote audit path is outside the repository')
    if (not isinstance(eval_quote_path, str) or not eval_quote_path
            or quote_abs != os.path.realpath(os.path.abspath(eval_quote_path))):
        raise ValueError('prereg quote audit path does not match evaluation')
    if prereg.get('quote_audit_genesis_sha256') != QUOTE_AUDIT_GENESIS_SHA256:
        raise ValueError('prereg quote audit genesis hash does not match')

    if str(prereg.get('markout_since') or '') != str(
            evaluation.get('markout_since') or ''):
        raise ValueError('prereg markout since does not match evaluation')
    if str(prereg.get('markout_until') or '') != str(
            evaluation.get('markout_until') or ''):
        raise ValueError('prereg markout until does not match evaluation')
    try:
        prereg_horizons = [
            _positive_int(x, 'prereg markout horizon')
            for x in prereg.get('markout_horizons')]
        eval_horizons = [
            _positive_int(x, 'evaluation markout horizon')
            for x in evaluation.get('markout_horizons')]
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('prereg markout horizons are invalid') from exc
    if prereg_horizons != eval_horizons:
        raise ValueError('prereg markout horizons do not match evaluation')
    if 'markout_slack_seconds' not in prereg:
        raise ValueError('prereg markout slack is missing')
    _same_number(prereg['markout_slack_seconds'],
                 evaluation.get('markout_slack_seconds'),
                 'markout slack')
    start_evidence = _verify_prereg_start_evidence(
        prereg_path, prereg, state_dir, config, since_epoch, deadline_epoch,
        prereg_sha256,
        expected_start_record_path=expected_start_record_path,
        expected_start_record_sha256=expected_start_record_sha256)
    verified = dict(prereg)
    verified.update(
        state_sha256=state_sha256,
        actual_state_config_sha256=actual_config,
        verified_prereg_sha256=prereg_sha256,
        start_record_path=start_evidence['path'],
        start_record_sha256=start_evidence['sha256'],
        start_record_preregistered_at=start_evidence['preregistered_at'],
        start_record_started_utc=start_evidence['started_utc'],
        start_record_started_epoch=start_evidence['started_epoch'],
    )
    return verified


def _markout_integer(value, label, *, minimum=0, maximum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f'{label} is invalid')
    if value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f'{label} is invalid')
    return value


def _markout_number(value, label, *, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{label} must be numeric')
    return _finite_number(value, label, minimum=minimum, maximum=maximum)


def _validate_finite_json_tree(value, label):
    """Reject NaN/Inf and non-JSON values throughout the artifact."""
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ValueError(f'{label} contains a non-finite number')
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_finite_json_tree(item, f'{label}[{index}]')
        return
    if isinstance(value, dict):
        for key, item in value.items():
            _validate_finite_json_tree(item, f'{label}.{key}')
        return
    raise ValueError(f'{label} contains an unsupported JSON value')


def _validate_markout_row(row, horizon, unique_purchases):
    if not isinstance(row, dict):
        raise ValueError(f'markout horizon {horizon} is not an object')
    raw_n = row.get('n')
    if isinstance(raw_n, bool) or not isinstance(raw_n, int) or raw_n < 0:
        raise ValueError(f'markout sample count for {horizon} is invalid')
    if raw_n > int(unique_purchases):
        raise ValueError(
            f'markout sample count for {horizon} exceeds purchases')
    n = raw_n
    median = _markout_number(
        row.get('median_drift'), f'markout median for {horizon}',
        minimum=-1.0, maximum=1.0)
    for key, minimum, maximum in (
            ('mean_drift', -1.0, 1.0), ('pickoff_frac', 0.0, 1.0)):
        if key not in row:
            raise ValueError(f'markout {key} for {horizon} is missing')
        _markout_number(
            row[key], f'markout {key} for {horizon}',
            minimum=minimum, maximum=maximum)
    return n, median


def _validate_markout_manifest(manifest, label, expected_path=None):
    if not isinstance(manifest, dict):
        raise ValueError(f'markout {label} provenance is missing')
    path = manifest.get('path')
    if not isinstance(path, str) or not path:
        raise ValueError(f'markout {label} path is invalid')
    if manifest.get('exists') is not True:
        raise ValueError(f'markout {label} was not present at generation time')
    size = _markout_integer(
        manifest.get('size'), f'markout {label} size')
    digest = manifest.get('sha256')
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError(f'markout {label} hash is malformed')
    full = os.path.realpath(os.path.abspath(path))
    if not os.path.isfile(full):
        raise ValueError(f'markout {label} file is missing')
    if expected_path is not None and full != os.path.realpath(
            os.path.abspath(expected_path)):
        raise ValueError(f'markout {label} path does not match study tape')
    before = os.path.getsize(full)
    if before > 0 and label in ('book_tape', 'empty_books'):
        with open(full, 'rb') as fh:
            fh.seek(-1, os.SEEK_END)
            if fh.read(1) != b'\n':
                raise ValueError(f'markout {label} is missing a final newline')
    actual = file_sha256(full)
    after = os.path.getsize(full)
    if before != size or after != size:
        raise ValueError(f'markout {label} size does not match file')
    if actual != digest:
        raise ValueError(f'markout {label} hash does not match file')
    return actual


def _validated_markout_code_hashes(expected_code_sha256):
    if expected_code_sha256 is None:
        return None
    if not isinstance(expected_code_sha256, dict):
        raise ValueError('markout code hash manifest is invalid')
    out = {}
    for relative, _module_name in MARKOUT_CODE_SOURCES:
        expected = expected_code_sha256.get(relative)
        if (not isinstance(expected, str)
                or not re.fullmatch(r'[0-9a-f]{64}', expected)):
            raise ValueError(f'markout code hash is missing or malformed: {relative}')
        out[relative] = expected
    return out


def _exec_verified_source(module, raw, path, dependencies):
    """Execute verified source without resolving local imports via sys.modules."""
    base_import = builtins.__import__

    def verified_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 0 and name in dependencies:
            return dependencies[name]
        if level == 0 and name in _TRUSTED_STDLIB_MODULES:
            return _TRUSTED_STDLIB_MODULES[name]
        return base_import(name, globals, locals, fromlist, level)

    module.__dict__.update(
        __file__=path,
        __package__='',
        __loader__=None,
        __spec__=None,
    )
    sandbox_builtins = dict(vars(builtins))
    sandbox_builtins['__import__'] = verified_import
    module.__dict__['__builtins__'] = sandbox_builtins
    exec(compile(raw, path, 'exec'), module.__dict__)


def _load_verified_runtime_module(relative, module_name, dependencies=None):
    """Load one local runtime dependency from repository source bytes."""
    path = _code_hash_path(relative)
    raw, digest = _read_bytes_once(path, f'verified source {relative}')
    module = types.ModuleType(module_name)
    module.__dict__['__source_sha256__'] = digest
    cwd = os.getcwd()
    try:
        os.chdir(REPO_ROOT)
        _exec_verified_source(module, raw, path, dependencies or {})
    finally:
        os.chdir(cwd)
    return module


_VERIFIED_PMLIB = _load_verified_runtime_module(
    'scripts/pmlib.py', '_target_verified_runtime_pmlib')
carry_gate = _load_verified_runtime_module(
    'scripts/carry_gate.py', '_target_verified_runtime_carry_gate',
    {'pmlib': _VERIFIED_PMLIB})


def _load_verified_markout_modules(expected_code_sha256=None):
    """Load pmlib/book_tape/adverse_selection from verified source bytes."""
    expected = _validated_markout_code_hashes(expected_code_sha256)
    sources = {}
    hashes = {}
    paths = {}
    for relative, module_name in MARKOUT_CODE_SOURCES:
        path = _code_hash_path(relative)
        raw, digest = _read_bytes_once(path, f'verified source {relative}')
        if expected is not None and digest != expected[relative]:
            raise ValueError(
                f'verified markout source hash mismatch for {relative}: '
                f'expected {expected[relative]} got {digest}')
        sources[module_name] = raw
        hashes[relative] = digest
        paths[module_name] = path

    cwd = os.getcwd()
    try:
        os.chdir(REPO_ROOT)
        pmlib_module = types.ModuleType(
            '_target_verified_pmlib_' + hashes['scripts/pmlib.py'][:12])
        _exec_verified_source(
            pmlib_module, sources['pmlib'], paths['pmlib'], {})

        book_tape_module = types.ModuleType(
            '_target_verified_book_tape_'
            + hashes['scripts/book_tape.py'][:12])
        _exec_verified_source(
            book_tape_module, sources['book_tape'], paths['book_tape'],
            {'pmlib': pmlib_module})

        adverse_module = types.ModuleType(
            '_target_verified_adverse_selection_'
            + hashes['scripts/adverse_selection.py'][:12])
        _exec_verified_source(
            adverse_module, sources['adverse_selection'],
            paths['adverse_selection'],
            {'pmlib': pmlib_module, 'book_tape': book_tape_module})
    finally:
        os.chdir(cwd)
    return adverse_module, hashes


def _stat_signature(stat):
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns,
            stat.st_ctime_ns)


def _snapshot_file_state(path):
    return _stat_signature(os.stat(path))


def _snapshot_tape(source_path, snapshot_path, expected_sha, expected_size):
    if (isinstance(expected_size, bool) or not isinstance(expected_size, int)
            or expected_size < 0):
        raise ValueError('markout tape snapshot expected size is invalid')
    source_path = os.path.realpath(os.path.abspath(source_path))
    with open(source_path, 'rb') as source:
        before = _stat_signature(os.fstat(source.fileno()))
        with open(snapshot_path, 'xb') as snapshot:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                snapshot.write(chunk)
            snapshot.flush()
            os.fsync(snapshot.fileno())
        after = _stat_signature(os.fstat(source.fileno()))
    if before != after:
        raise ValueError('markout tape changed while taking snapshot')
    actual_size = os.path.getsize(snapshot_path)
    actual_sha = file_sha256(snapshot_path)
    if actual_size != expected_size or actual_sha != expected_sha:
        raise ValueError('markout tape snapshot does not match manifest')
    return dict(
        path=snapshot_path,
        sha256=actual_sha,
        size=actual_size,
        signature=_snapshot_file_state(snapshot_path),
    )


def _assert_snapshot_stable(snapshot, label):
    if (_snapshot_file_state(snapshot['path']) != snapshot['signature']
            or os.path.getsize(snapshot['path']) != snapshot['size']
            or file_sha256(snapshot['path']) != snapshot['sha256']):
        raise ValueError(f'markout {label} snapshot changed during recomputation')


def _verify_markout_statistics(purchase_events, books_path, empty_books_path,
                               since, cutoff, horizons, slack, overall,
                               recorded_max_observed, expected_book_sha,
                               expected_empty_sha, expected_book_size,
                               expected_empty_size, expected_code_sha256=None):
    """Recompute markout aggregates from the hashed tape and purchase ledger."""
    adverse, module_hashes = _load_verified_markout_modules(
        expected_code_sha256)

    purchases = [event for event in _dedupe_events(purchase_events)
                 if event.get('ev') in PURCHASE_EVS]
    conds = {event.get('cond') for event in purchases if event.get('cond')}
    snapshot_root = os.path.dirname(os.path.realpath(os.path.abspath(books_path)))
    with tempfile.TemporaryDirectory(
            prefix='target-markout-snapshot-', dir=snapshot_root) as tmpdir:
        same_source = os.path.realpath(os.path.abspath(books_path)) == (
            os.path.realpath(os.path.abspath(empty_books_path)))
        if same_source and (
                expected_book_sha != expected_empty_sha
                or expected_book_size != expected_empty_size):
            raise ValueError('markout book and empty-book manifests disagree')
        books_snapshot = _snapshot_tape(
            books_path, os.path.join(tmpdir, 'books.jsonl'),
            expected_book_sha, expected_book_size)
        empty_snapshot = (books_snapshot if same_source else _snapshot_tape(
            empty_books_path, os.path.join(tmpdir, 'books_empty.jsonl'),
            expected_empty_sha, expected_empty_size))
        idx = adverse.load_mid_index(
            conds, books_path=books_snapshot['path'],
            empty_path=empty_snapshot['path'], until=cutoff,
            max_horizon=max(horizons), slack=slack)
        _assert_snapshot_stable(books_snapshot, 'book tape')
        _assert_snapshot_stable(empty_snapshot, 'empty-book tape')
        rows = adverse.fill_drifts(
            purchases, idx, horizons=tuple(horizons), city_map={},
            since=since, until=cutoff, slack=slack)
        _assert_snapshot_stable(books_snapshot, 'book tape')
        _assert_snapshot_stable(empty_snapshot, 'empty-book tape')
    expected = adverse.overall_summary(rows, horizons=tuple(horizons))
    for horizon in horizons:
        key = str(horizon)
        recorded = overall.get(key)
        computed = expected[key]
        if not isinstance(recorded, dict):
            raise ValueError(f'markout horizon {key} is missing for verification')
        if int(recorded.get('n')) != int(computed['n']):
            raise ValueError(f'markout sample count for {key} does not recompute')
        for field in ('mean_drift', 'median_drift', 'pickoff_frac'):
            left = recorded.get(field)
            right = computed[field]
            if right is None:
                if left is not None:
                    raise ValueError(f'markout {field} for {key} does not recompute')
                continue
            if left is None or abs(float(left) - float(right)) > 1e-12:
                raise ValueError(f'markout {field} for {key} does not recompute')
    observed = [ts for values in idx.values() for ts, _mid in values]
    actual_max = max(observed, default=None)
    if actual_max != recorded_max_observed:
        raise ValueError('markout max_observed_ts does not recompute from book tape')
    return module_hashes


def _selected_in_window_purchases(events, since, cutoff):
    """Return study purchases, rejecting prints that predate study inception."""
    since = _finite_number(since, 'study since', minimum=0.0)
    cutoff = _finite_number(cutoff, 'study cutoff', minimum=0.0)
    selected = []
    for index, event in enumerate(events):
        if event.get('ev') not in PURCHASE_EVS:
            continue
        ts = _ledger_event_ts(event, index)
        if ts < since or ts > cutoff:
            continue
        print_ts = _number(event, 'print_ts', index, positive=True)
        if print_ts > ts + EVENT_TOLERANCE:
            raise ValueError(
                f'event {index} {event.get("ev")} print_ts is after booking ts')
        if print_ts < since:
            raise ValueError(
                f'event {index} {event.get("ev")} print_ts precedes study since')
        selected.append(event)
    return selected


def load_markout(path, *, since, cutoff, source_events_sha256,
                 selected_purchases, unique_purchases,
                 source_events_size=None,
                 expected_horizons=MARKOUT_HORIZONS,
                 expected_slack=MARKOUT_SLACK,
                 books_path=None, empty_books_path=None,
                 purchase_events=None, expected_markout_sha256=None,
                 expected_code_sha256=None):
    """Load markout evidence only when it is bound to this exact ledger cut."""
    if not path or not os.path.isfile(path):
        raise ValueError('missing markout JSON')
    if purchase_events is None:
        raise ValueError('markout purchase events are required for verification')
    data, markout_sha256 = _load_json_file_once(path, 'markout JSON')
    if (expected_markout_sha256 is not None
            and markout_sha256 != expected_markout_sha256):
        raise ValueError('markout hash does not match verified evidence')
    if not isinstance(data, dict):
        raise ValueError('markout JSON is not an object')
    _validate_finite_json_tree(data, 'markout JSON')
    if (isinstance(data.get('schema_version'), bool)
            or not isinstance(data.get('schema_version'), int)
            or data.get('schema_version') != 1):
        raise ValueError('markout schema_version is unsupported')
    markout_since = _markout_number(
        data.get('since'), 'markout since', minimum=0.0)
    markout_until = _markout_number(
        data.get('until'), 'markout until', minimum=0.0)
    since = _markout_number(since, 'study since', minimum=0.0)
    cutoff = _markout_number(cutoff, 'study cutoff', minimum=0.0)
    if markout_until < markout_since:
        raise ValueError('markout since/until window is invalid')
    if abs(markout_since - since) > 1e-9:
        raise ValueError('markout since does not match study since')
    if abs(markout_until - cutoff) > 1e-9:
        raise ValueError('markout until does not match study cutoff')

    provenance = data.get('provenance')
    source = data.get('source_events')
    if not isinstance(provenance, dict) or not isinstance(source, dict):
        raise ValueError('markout provenance/source_events are missing')
    if provenance.get('generator') != 'scripts/adverse_selection.py':
        raise ValueError('markout generator is not recognized')
    prov_since = _markout_number(
        provenance.get('since'), 'markout provenance since', minimum=0.0)
    prov_until = _markout_number(
        provenance.get('until'), 'markout provenance until', minimum=0.0)
    if (abs(prov_since - since) > 1e-9
            or abs(prov_until - cutoff) > 1e-9):
        raise ValueError('markout provenance window does not match study')

    actual_sha = str(source_events_sha256)
    if not re.fullmatch(r'[0-9a-f]{64}', actual_sha):
        raise ValueError('markout source event hash is malformed')
    for obj, label in ((source, 'source_events'), (provenance, 'provenance')):
        if obj.get('source_events_sha256', obj.get('sha256')) != actual_sha:
            raise ValueError(f'markout {label} source event hash mismatch')
    if source_events_size is not None:
        source_events_size = _markout_integer(
            source_events_size, 'study source event size')
        for obj, label in ((source, 'source_events'), (provenance, 'provenance')):
            key = 'size' if label == 'source_events' else 'source_events_size'
            recorded = _markout_integer(
                obj.get(key), f'markout {label} source event size')
            if recorded != source_events_size:
                raise ValueError(
                    f'markout {label} source event size mismatch')
    else:
        for obj, label in ((source, 'source_events'), (provenance, 'provenance')):
            key = 'size' if label == 'source_events' else 'source_events_size'
            if key in obj:
                _markout_integer(obj.get(key),
                                 f'markout {label} source event size')

    selected_purchases = _markout_integer(
        selected_purchases, 'study selected purchase count')
    unique_purchases = _markout_integer(
        unique_purchases, 'study unique purchase count')
    selected_events = _selected_in_window_purchases(
        purchase_events, since, cutoff)
    if len(selected_events) != selected_purchases:
        raise ValueError('markout selected purchase count does not match ledger')
    actual_unique = len({_dedupe_key(event) for event in selected_events})
    if actual_unique != unique_purchases:
        raise ValueError('markout unique purchase count does not match ledger')
    if selected_purchases < unique_purchases:
        raise ValueError('selected purchases must be >= unique purchases')
    for obj, label in ((source, 'source_events'), (provenance, 'provenance')):
        if _markout_integer(
                obj.get('selected_purchases'),
                f'markout {label} selected purchase count') != selected_purchases:
            raise ValueError(f'markout {label} selected purchase count mismatch')
        if _markout_integer(
                obj.get('unique_purchases'),
                f'markout {label} unique purchase count') != unique_purchases:
            raise ValueError(f'markout {label} unique purchase count mismatch')
    if _markout_integer(
            data.get('purchases'), 'markout unique purchase total') != unique_purchases:
        raise ValueError('markout unique purchase total mismatch')

    raw_horizons = provenance.get('horizons')
    if not isinstance(raw_horizons, list):
        raise ValueError('markout horizons are invalid')
    horizons = [_markout_integer(
        value, 'markout horizon', minimum=1) for value in raw_horizons]
    expected = [_markout_integer(
        value, 'expected markout horizon', minimum=1)
        for value in expected_horizons]
    if horizons != expected:
        raise ValueError('markout horizons do not match study policy')
    slack = _markout_number(
        provenance.get('slack_seconds'), 'markout slack', minimum=0.0)
    expected_slack = _markout_number(
        expected_slack, 'expected markout slack', minimum=0.0)
    if abs(slack - expected_slack) > 1e-9:
        raise ValueError('markout slack does not match study policy')
    observation_cap = cutoff + max(expected) + slack
    recorded_cap = _markout_number(
        provenance.get('observation_cap'), 'markout book observation cap',
        minimum=0.0)
    if abs(recorded_cap - observation_cap) > 1e-9:
        raise ValueError('markout book observation cap does not match study')
    raw_max_observed = provenance.get('max_observed_ts')
    max_observed = (None if raw_max_observed is None else _markout_number(
        raw_max_observed, 'markout max observed timestamp', minimum=0.0))
    if max_observed is not None and (
            max_observed < since - 1e-9
            or max_observed > observation_cap + 1e-9):
        raise ValueError('markout book observations exceed the study cap')

    overall = data.get('overall')
    if not isinstance(overall, dict):
        raise ValueError('markout JSON missing overall')
    out = {}
    total_samples = 0
    for horizon, key in (('600', 'markout_10m_median'),
                         ('3600', 'markout_1h_median')):
        row = overall.get(horizon)
        n, median = _validate_markout_row(row, horizon, unique_purchases)
        out[key] = median
        out['markout_10m_n' if horizon == '600' else 'markout_1h_n'] = n
        total_samples += n

    by_city = data.get('by_city')
    if by_city is not None:
        if not isinstance(by_city, dict):
            raise ValueError('markout by_city is invalid')
        for city, row in by_city.items():
            if not isinstance(city, str) or not city:
                raise ValueError('markout by_city key is invalid')
            _validate_markout_row(row, f'by_city {city}', unique_purchases)

    if total_samples > 0 and max_observed is None:
        raise ValueError(
            'markout max_observed_ts is required when samples exist')
    book_tape = provenance.get('book_tape')
    empty_books = provenance.get('empty_books')
    if total_samples > 0:
        if (not isinstance(book_tape, dict)
                or _markout_integer(
                    book_tape.get('size'), 'markout book_tape size') <= 0):
            raise ValueError('markout book_tape is empty despite samples')
        book_tape_sha = _validate_markout_manifest(
            book_tape, 'book_tape', expected_path=books_path)
        empty_books_sha = _validate_markout_manifest(
            empty_books, 'empty_books', expected_path=empty_books_path)
    else:
        book_tape_sha = (None if book_tape is None else _validate_markout_manifest(
            book_tape, 'book_tape', expected_path=books_path))
        empty_books_sha = (None if empty_books is None else _validate_markout_manifest(
            empty_books, 'empty_books', expected_path=empty_books_path))

    verification_books = books_path or (
        book_tape.get('path') if isinstance(book_tape, dict) else None)
    verification_empty = empty_books_path or (
        empty_books.get('path') if isinstance(empty_books, dict) else None)
    module_hashes = None
    if total_samples > 0:
        module_hashes = _verify_markout_statistics(
            selected_events, verification_books, verification_empty,
            since, cutoff, expected, slack, overall, max_observed,
            book_tape_sha, empty_books_sha,
            _markout_integer(book_tape.get('size'), 'markout book_tape size'),
            _markout_integer(
                empty_books.get('size'), 'markout empty_books size'),
            expected_code_sha256=expected_code_sha256)

    out.update(
        markout_sha256=markout_sha256,
        markout_purchases=int(unique_purchases),
        markout_selected_purchases=int(selected_purchases),
        markout_source_events_sha256=actual_sha,
        markout_observation_cap=observation_cap,
        markout_max_observed_ts=max_observed,
        markout_book_tape_sha256=book_tape_sha,
        markout_empty_books_sha256=empty_books_sha,
        markout_adverse_selection_sha256=(
            module_hashes.get('scripts/adverse_selection.py')
            if module_hashes is not None else None),
        markout_book_tape_module_sha256=(
            module_hashes.get('scripts/book_tape.py')
            if module_hashes is not None else None),
        markout_pmlib_module_sha256=(
            module_hashes.get('scripts/pmlib.py')
            if module_hashes is not None else None),
    )
    if file_sha256(path) != markout_sha256:
        raise ValueError('markout JSON changed during verification')
    return out

def _state_metadata(st):
    """Return conflict-free market metadata keyed by conditionId.

    Quantities never come from this mapping.  It only supplies the slug/end
    information needed to attribute replayed positions to a city and event.
    Every authoritative source must agree when it supplies the same field.
    """
    if not isinstance(st, dict):
        raise ValueError('state is not an object')
    out = {}
    sections = (
        ('positions', lambda row: row),
        ('_books_last', lambda row: row),
        ('_end', lambda row: {'end': row}),
    )
    for section, adapt in sections:
        rows = st.get(section) or {}
        if not isinstance(rows, dict):
            raise ValueError(f'state.{section} is not an object')
        for cond, raw in rows.items():
            if not isinstance(cond, str) or not cond:
                raise ValueError('state metadata has an invalid conditionId')
            row = adapt(raw)
            if not isinstance(row, dict):
                raise ValueError(
                    f'state.{section} metadata for {cond} is not an object')
            meta = out.setdefault(cond, {})
            slug = row.get('slug')
            if slug is not None:
                if not isinstance(slug, str) or not slug:
                    raise ValueError(
                        f'state metadata slug for {cond} is invalid')
                if 'slug' in meta and meta['slug'] != slug:
                    raise ValueError(
                        f'state metadata slug conflict for {cond}')
                meta['slug'] = slug
            end = row.get('end')
            if end is not None:
                if not isinstance(end, str) or carry_gate.epoch_iso(end) is None:
                    raise ValueError(
                        f'state metadata end for {cond} is invalid')
                if 'end' in meta and meta['end'] != end:
                    raise ValueError(
                        f'state metadata end conflict for {cond}')
                meta['end'] = end
    return out


def _bind_formal_event_metadata(events, state):
    """Require event slug/end to equal authoritative state metadata.

    The returned copies always carry state-bound metadata, so city/event
    concentration and settlement coverage cannot be changed by self-declared
    event fields.
    """
    metadata = _state_metadata(state)
    required = set()
    positions = state.get('positions') or {} if isinstance(state, dict) else {}
    if not isinstance(positions, dict):
        raise ValueError('state.positions is not an object')
    required.update(positions)
    for event in events:
        if event.get('ev') == QUOTE_AUDIT_EV:
            continue
        cond = event.get('cond')
        if not isinstance(cond, str) or not cond:
            raise ValueError('event has no conditionId metadata binding')
        required.add(cond)
    for cond in sorted(required):
        meta = metadata.get(cond) or {}
        if not meta.get('slug'):
            raise ValueError(
                f'state metadata missing slug for event condition {cond}')
        if not meta.get('end'):
            raise ValueError(
                f'state metadata missing end for event condition {cond}')
    bound = []
    for event in events:
        if event.get('ev') == QUOTE_AUDIT_EV:
            bound.append(event)
            continue
        cond = event.get('cond')
        slug, end = _event_metadata(event, -1, True)
        meta = metadata[cond]
        if slug != meta['slug']:
            raise ValueError(
                f'event slug metadata does not match state for {cond}')
        if end != meta['end']:
            raise ValueError(
                f'event end metadata does not match state for {cond}')
        row = dict(event)
        row['slug'] = meta['slug']
        row['end'] = meta['end']
        bound.append(row)
    return bound


def replay_state_at(events, cutoff, state=None, require_metadata=True):
    """Reconstruct open positions at (and including) ``cutoff``.

    Only the ledger is authoritative for quantities and cost.  End/slug
    metadata is copied from state so the replayed book keeps city/event
    attribution even after the live state has rotated or merged that market.
    """
    positions, _peak, _audit = _replay_at(
        events, cutoff, state, require_metadata=require_metadata)
    return positions


def _replay_at(events, cutoff, state=None, require_metadata=True):
    try:
        cutoff = float(cutoff)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('cutoff must be numeric') from exc
    if not math.isfinite(cutoff) or cutoff < 0:
        raise ValueError('cutoff must be finite and >= 0')

    def number(value, label, minimum=None, maximum=None):
        if isinstance(value, bool):
            raise ValueError(f'{label} must be numeric')
        try:
            value = float(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{label} must be numeric') from exc
        if not math.isfinite(value):
            raise ValueError(f'{label} must be finite')
        if minimum is not None and value < minimum:
            raise ValueError(f'{label} is below its minimum')
        if maximum is not None and value > maximum:
            raise ValueError(f'{label} is above its maximum')
        return value

    def condition(event, typ):
        cond = event.get('cond')
        if not isinstance(cond, str) or not cond:
            raise ValueError(f'{typ} event has no conditionId')
        return cond

    def blank():
        return dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0)

    def check_meta(pos, event, typ):
        slug, end = _event_metadata(event, -1, require_metadata)
        if slug is not None and pos.get('slug') not in (None, slug):
            raise ValueError(f'{typ} slug does not match open position')
        if end is not None and pos.get('end') not in (None, end):
            raise ValueError(f'{typ} end does not match open position')
        if pos.get('slug') is None and slug is not None:
            pos['slug'] = slug
        if pos.get('end') is None and end is not None:
            pos['end'] = end

    def add_shares(cond, leg, size, price, ts, slug=None, end=None):
        pos = positions.setdefault(cond, blank())
        if slug is not None and pos.get('slug') not in (None, slug):
            raise ValueError(f'purchase slug does not match open position {cond}')
        if end is not None and pos.get('end') not in (None, end):
            raise ValueError(f'purchase end does not match open position {cond}')
        if slug is not None:
            pos['slug'] = slug
        if end is not None:
            pos['end'] = end
        if pos[leg] <= 1e-12:
            pos[leg + '_ts'] = ts
        pos[leg] += size
        pos[leg + '_cost'] += size * price
        if not all(_finite(pos[k]) for k in
                   ('yes', 'no', 'yes_cost', 'no_cost')):
            raise ValueError(f'replayed position {cond} is not finite')

    def remove_shares(cond, leg, size, tolerance=EVENT_TOLERANCE):
        pos = positions.get(cond)
        if not pos:
            raise ValueError(f'{leg} reduction has no open position for {cond}')
        available = pos[leg]
        if size > available + tolerance:
            raise ValueError(f'{leg} reduction exceeds position for {cond}')
        size = min(size, available)
        avg = pos[leg + '_cost'] / available if available > 1e-12 else 0.0
        pos[leg] -= size
        pos[leg + '_cost'] -= avg * size
        if pos[leg] <= 1e-9:
            pos[leg] = 0.0
            pos[leg + '_cost'] = 0.0
            pos.pop(leg + '_ts', None)
        if pos['yes'] <= 1e-9 and pos['no'] <= 1e-9:
            positions.pop(cond, None)
        return avg * size

    def residual_cost():
        total = 0.0
        for pos in positions.values():
            y, n = pos['yes'], pos['no']
            if y > n + 1e-12:
                total += (y - n) * (pos['yes_cost'] / y)
            elif n > y + 1e-12:
                total += (n - y) * (pos['no_cost'] / n)
        return total

    def open_cost():
        return sum(pos['yes_cost'] + pos['no_cost']
                   for pos in positions.values())

    def open_group_peaks():
        city_costs = {}
        event_costs = {}
        for pos in positions.values():
            cost = pos['yes_cost'] + pos['no_cost']
            slug = pos.get('slug') or ''
            match = CITY_RE.search(slug)
            city = match.group(1) if match else '?'
            event = carry_gate.event_key(slug)
            city_costs[city] = city_costs.get(city, 0.0) + cost
            event_costs[event] = event_costs.get(event, 0.0) + cost
        return (max(city_costs.values(), default=0.0),
                max(event_costs.values(), default=0.0))

    ordered = _ledger_events_until(
        events, cutoff, require_metadata=require_metadata)

    positions = {}
    residual_peak = 0.0
    audit = dict(
        fresh_yes_initiations=0,
        unbacked_completions=0,
        pair_cost_violations=0,
        max_pair_cost=0.0,
        open_cost_peak=0.0,
        max_city_cost_peak=0.0,
        max_event_cost_peak=0.0,
    )

    def purchase_backing_audit(events):
        """Audit fresh YES starts at the instant of every purchase.

        A later same-second NO purchase must not retroactively erase a moment
        in which the book held an unmatched YES leg.  This is intentionally
        conservative when row order is ambiguous: only an opposite-leg
        purchase already present before the YES purchase can back it.
        """
        by_cond = {}
        fresh_yes = unbacked = 0

        def unmatched(state):
            return max(0.0, float(state.get('yes', 0.0))
                       - float(state.get('no', 0.0)))

        for event in events:
            typ = event.get('ev')
            cond = event.get('cond')
            if typ == QUOTE_AUDIT_EV:
                continue
            state = by_cond.setdefault(cond, {'yes': 0.0, 'no': 0.0})
            if typ in PURCHASE_EVS:
                leg = event['leg']
                size = float(event['size'])
                opposite = 'no' if leg == 'yes' else 'yes'
                backing = max(0.0, state[opposite] - state[leg])
                if (typ in ('complete', 'complete_naked')
                        and size > backing + EVENT_TOLERANCE):
                    unbacked += 1
                if leg == 'yes':
                    before = unmatched(state)
                    state['yes'] += size
                    after = unmatched(state)
                    if before <= EVENT_TOLERANCE and after > EVENT_TOLERANCE:
                        fresh_yes += 1
                else:
                    state['no'] += size
                continue
            if typ == 'merge':
                matched = min(float(event['size']), state['yes'], state['no'])
                state['yes'] -= matched
                state['no'] -= matched
            elif typ in ('flatten', 'flatten_naked'):
                leg = event['leg']
                state[leg] = max(0.0, state[leg] - float(event['size']))
            elif typ == 'settle':
                state['yes'] = state['no'] = 0.0
        return dict(fresh_yes_initiations=fresh_yes,
                    unbacked_completions=unbacked)

    audit.update(purchase_backing_audit(ordered))

    def note_pair(cond):
        pos = positions.get(cond)
        if not pos or pos['yes'] <= EVENT_TOLERANCE or pos['no'] <= EVENT_TOLERANCE:
            return
        pair_cost = (pos['yes_cost'] / pos['yes'] +
                     pos['no_cost'] / pos['no'])
        audit['max_pair_cost'] = max(audit['max_pair_cost'], pair_cost)
        if pair_cost > 1.0 + EVENT_VALUE_TOLERANCE:
            audit['pair_cost_violations'] += 1

    for index, event in enumerate(ordered):
        ts = _ledger_event_ts(event, index)
        typ = event.get('ev')
        if typ == QUOTE_AUDIT_EV:
            continue
        cond = condition(event, typ)
        if typ in ('fill', 'complete', 'complete_naked'):
            leg = event.get('leg')
            if leg not in ('yes', 'no'):
                raise ValueError(f'{typ} event has an invalid leg')
            size = number(event.get('size'), f'{typ} size',
                          minimum=MIN_PURCHASE_SIZE)
            price = number(event.get('price'), f'{typ} price',
                           minimum=MIN_PURCHASE_PRICE, maximum=1.0)
            slug, end = _event_metadata(event, index, require_metadata)
            add_shares(cond, leg, size, price, ts, slug=slug, end=end)
            note_pair(cond)
            residual_peak = max(residual_peak, residual_cost())
            audit['open_cost_peak'] = max(audit['open_cost_peak'], open_cost())
            city_peak, event_peak = open_group_peaks()
            audit['max_city_cost_peak'] = max(
                audit['max_city_cost_peak'], city_peak)
            audit['max_event_cost_peak'] = max(
                audit['max_event_cost_peak'], event_peak)
        elif typ == 'merge':
            size = number(event.get('size'), 'merge size', minimum=0.0)
            if size <= 0:
                raise ValueError('merge event has a non-positive size')
            pos = positions.get(cond)
            if not pos or size > min(pos['yes'], pos['no']) + EVENT_TOLERANCE:
                raise ValueError(f'merge exceeds open pair for {cond}')
            check_meta(pos, event, 'merge')
            note_pair(cond)
            matched = min(size, pos['yes'], pos['no'])
            cost_removed = remove_shares(cond, 'yes', matched)
            cost_removed += remove_shares(cond, 'no', matched)
            gain = number(event.get('gain'), 'merge gain')
            expected_gain = matched - cost_removed
            if abs(gain - expected_gain) > EVENT_VALUE_TOLERANCE:
                raise ValueError('merge gain does not match replayed cost basis')
            residual_peak = max(residual_peak, residual_cost())
            audit['open_cost_peak'] = max(audit['open_cost_peak'], open_cost())
            city_peak, event_peak = open_group_peaks()
            audit['max_city_cost_peak'] = max(
                audit['max_city_cost_peak'], city_peak)
            audit['max_event_cost_peak'] = max(
                audit['max_event_cost_peak'], event_peak)
        elif typ in ('flatten', 'flatten_naked'):
            leg = event.get('leg')
            if leg not in ('yes', 'no'):
                raise ValueError(f'{typ} event has an invalid leg')
            size = number(event.get('size'), f'{typ} size', minimum=0.0)
            if size <= 0:
                raise ValueError(f'{typ} event has a non-positive size')
            pos = positions.get(cond)
            if not pos:
                raise ValueError(f'{typ} has no open position for {cond}')
            check_meta(pos, event, typ)
            available = pos[leg]
            if size > available + EVENT_TOLERANCE:
                raise ValueError(f'{typ} exceeds open position for {cond}')
            size = min(size, available)
            current_avg = (pos[leg + '_cost'] / available
                           if available > 1e-12 else 0.0)
            avg = number(event.get('avg'), f'{typ} avg',
                         minimum=0.0, maximum=1.0)
            price = number(event.get('price'), f'{typ} price',
                           minimum=0.0, maximum=1.0)
            pnl = number(event.get('pnl'), f'{typ} pnl')
            if abs(avg - current_avg) > EVENT_VALUE_TOLERANCE:
                raise ValueError(f'{typ} avg does not match replayed cost basis')
            expected_pnl = (price - current_avg) * size
            if abs(pnl - expected_pnl) > EVENT_VALUE_TOLERANCE:
                raise ValueError(f'{typ} pnl does not match replayed cost basis')
            remove_shares(cond, leg, size)
            residual_peak = max(residual_peak, residual_cost())
            audit['open_cost_peak'] = max(audit['open_cost_peak'], open_cost())
            city_peak, event_peak = open_group_peaks()
            audit['max_city_cost_peak'] = max(
                audit['max_city_cost_peak'], city_peak)
            audit['max_event_cost_peak'] = max(
                audit['max_event_cost_peak'], event_peak)
        elif typ == 'settle':
            pos = positions.get(cond)
            if not pos:
                raise ValueError(f'settle event has no open position for {cond}')
            check_meta(pos, event, 'settle')
            note_pair(cond)
            yes_qty = number(event.get('yes'), 'settle yes', minimum=0.0)
            no_qty = number(event.get('no'), 'settle no', minimum=0.0)
            if (abs(yes_qty - pos['yes']) > SETTLEMENT_TOLERANCE
                    or abs(no_qty - pos['no']) > SETTLEMENT_TOLERANCE):
                raise ValueError('settle quantities do not match replayed holdings')
            payout = number(event.get('payout'), 'settle payout', minimum=0.0)
            if yes_qty > EVENT_TOLERANCE and no_qty > EVENT_TOLERANCE:
                if payout <= EVENT_TOLERANCE:
                    raise ValueError('settle payout is zero for a paired position')
            if (payout > SETTLEMENT_TOLERANCE
                    and abs(payout - yes_qty) > SETTLEMENT_TOLERANCE
                    and abs(payout - no_qty) > SETTLEMENT_TOLERANCE):
                raise ValueError('settle payout does not match a settled leg')
            pnl = number(event.get('pnl'), 'settle pnl')
            expected_pnl = payout - (pos['yes_cost'] + pos['no_cost'])
            if abs(pnl - expected_pnl) > SETTLEMENT_VALUE_TOLERANCE:
                raise ValueError('settle pnl does not match replayed cost basis')
            positions.pop(cond, None)
            residual_peak = max(residual_peak, residual_cost())
            audit['open_cost_peak'] = max(audit['open_cost_peak'], open_cost())
            city_peak, event_peak = open_group_peaks()
            audit['max_city_cost_peak'] = max(
                audit['max_city_cost_peak'], city_peak)
            audit['max_event_cost_peak'] = max(
                audit['max_event_cost_peak'], event_peak)

    if not require_metadata:
        metadata = _state_metadata(state or {})
        for cond, pos in positions.items():
            meta = metadata.get(cond) or {}
            if meta.get('slug'):
                pos['slug'] = meta['slug']
            if meta.get('end'):
                pos['end'] = meta['end']
    return positions, residual_peak, audit


def _risk_from_positions(positions, residual_peak=0.0):
    total = 0.0
    residual = 0.0
    by_city = {}
    by_event = {}
    for cond, pos in positions.items():
        if not isinstance(pos, dict):
            continue
        try:
            y = float(pos.get('yes') or 0)
            n = float(pos.get('no') or 0)
            yc = float(pos.get('yes_cost') or 0)
            nc = float(pos.get('no_cost') or 0)
        except (TypeError, ValueError, OverflowError):
            continue
        if not all(_finite(value) for value in (y, n, yc, nc)):
            continue
        cost = yc + nc
        shares = y + n
        if shares <= 1e-9 or cost <= 1e-9:
            continue
        total += cost
        if y > n + 1e-12:
            residual += (y - n) * (yc / y)
        elif n > y + 1e-12:
            residual += (n - y) * (nc / n)
        slug = pos.get('slug') or ''
        city_match = CITY_RE.search(slug)
        city = city_match.group(1) if city_match else '?'
        event = carry_gate.event_key(slug)
        by_city[city] = by_city.get(city, 0.0) + cost
        by_event[event] = by_event.get(event, 0.0) + cost
    try:
        peak = float(residual_peak or 0.0)
    except (TypeError, ValueError, OverflowError):
        peak = 0.0
    if not _finite(peak) or peak < 0:
        peak = 0.0
    return dict(
        residual_cost=residual,
        open_cost=total,
        residual_peak=peak,
        max_city_cost=max(by_city.values(), default=0.0),
        max_event_cost=max(by_event.values(), default=0.0),
        city_cost=by_city,
        event_cost=by_event,
    )


def position_risk(st):
    """Risk of the current state book (legacy/current-state diagnostic)."""
    positions = st.get('positions') or {}
    try:
        peak = float(st.get('residual_peak') or 0.0)
    except (TypeError, ValueError, OverflowError):
        peak = 0.0
    risk = _risk_from_positions(positions, peak)
    risk['residual_peak'] = max(risk['residual_cost'], risk['residual_peak'])
    return risk


def replay_risk_at(events, cutoff, state=None, require_metadata=True):
    """Risk metrics for the event-reconstructed book at ``cutoff``."""
    positions, peak, audit = _replay_at(
        events, cutoff, state, require_metadata=require_metadata)
    risk = _risk_from_positions(positions, peak)
    risk.update(audit)
    risk['positions'] = positions
    return risk


def _canonical_event(event):
    return json.dumps(event, sort_keys=True, separators=(',', ':'),
                      allow_nan=False)


def _dedupe_key(event):
    """Semantic execution identity; mutable quote provenance is not an ID."""
    if event.get('ev') not in PURCHASE_EVS:
        return _canonical_event(event)
    def normalized(value):
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return value
        return value

    identity = {
        'ev': event.get('ev'),
        'print_ts': normalized(event.get('print_ts')),
        'cond': event.get('cond'), 'leg': event.get('leg'),
        'price': normalized(event.get('price')),
        'size': normalized(event.get('size')),
        'wallet': str(event.get('wallet') or '').lower(),
        'asset': event.get('asset'),
        'side': str(event.get('side') or '').lower(),
        'cause': event.get('cause'),
        't0': normalized(event.get('t0')),
    }
    # Booking time is transport metadata once the authoritative market print
    # time exists; the same execution can be replayed with a later booking ts.
    if event.get('print_ts') is None:
        identity['ts'] = normalized(event.get('ts'))
    return json.dumps(identity, sort_keys=True, separators=(',', ':'),
                      allow_nan=False)


def _dedupe_events(events):
    out = []
    seen = set()
    for event in events:
        key = _dedupe_key(event)
        if key in seen:
            continue
        seen.add(key)
        out.append(event)
    return out


def load_complete_ledger(state_dir):
    """Read a formal ledger without tolerating a torn or malformed tail."""
    path = os.path.join(state_dir, 'events.jsonl')
    with open(path, 'rb') as fh:
        raw = fh.read()
    if raw and not raw.endswith(b'\n'):
        raise ValueError('event ledger is missing a final newline')
    events = []
    lines = raw.split(b'\n')
    for lineno, raw_line in enumerate(lines, 1):
        if not raw_line.strip():
            if lineno == len(lines):
                break
            raise ValueError(f'event ledger line {lineno} is blank')
        try:
            line = raw_line.decode('utf-8')
            event = carry_gate.pmlib.loads_strict(line)
        except Exception as exc:
            raise ValueError(
                f'event ledger line {lineno} is not valid strict JSON') from exc
        if not isinstance(event, dict):
            raise ValueError(f'event ledger line {lineno} is not an object')
        events.append(event)
    return events, raw


def load_quote_audit(path):
    """Load the append-only quote audit sidecar with the same torn-line rules."""
    if not path or not os.path.exists(path):
        return [], b''
    with open(path, 'rb') as fh:
        raw = fh.read()
    if raw and not raw.endswith(b'\n'):
        raise ValueError('quote audit is missing a final newline')
    lines = raw.split(b'\n')
    events = []
    for lineno, raw_line in enumerate(lines, 1):
        if not raw_line.strip():
            if lineno == len(lines):
                break
            raise ValueError(f'quote audit line {lineno} is blank')
        try:
            event = carry_gate.pmlib.loads_strict(raw_line.decode('utf-8'))
        except Exception as exc:
            raise ValueError(f'quote audit line {lineno} is invalid JSON') from exc
        events.append(_validate_quote_audit_event(event, lineno - 1))
    return events, raw


def _purchase_event_counts(events, since, cutoff):
    selected = _selected_in_window_purchases(events, since, cutoff)
    unique = len({_dedupe_key(event) for event in selected})
    return len(selected), unique


def ledger_cash_drawdown_stats(events, settlement_only=False):
    """Realized-cash drawdown using event.ts and no print/state fallback."""
    ordered = []
    count = 0
    for index, event in enumerate(events):
        typ = event.get('ev')
        if typ not in ('merge', 'settle', 'flatten', 'flatten_naked'):
            continue
        if settlement_only and typ != 'settle':
            continue
        ts = _ledger_event_ts(event, -1)
        value = float(event.get('gain') if typ == 'merge' else event.get('pnl'))
        if not math.isfinite(value):
            raise ValueError('realized cash event has a non-finite value')
        ordered.append((ts, index, value))
        count += 1
    cum = peak = maxdd = min_cum = 0.0
    for _ts, _index, value in sorted(ordered):
        cum += value
        peak = max(peak, cum)
        maxdd = max(maxdd, peak - cum)
        min_cum = min(min_cum, cum)
    return dict(peak=peak, min=min_cum, maxdd=maxdd,
                loss_from_start=max(0.0, -min_cum), events=count)


def settlement_coverage(positions, events, now, settle_lag_hours=0.0,
                        grace=3600.0):
    """Coverage from cutoff settlement events and event-carried end metadata."""
    now = float(now)
    lag = float(settle_lag_hours)
    grace = float(grace)
    if (not all(math.isfinite(v) and v >= 0 for v in (now, lag, grace))):
        raise ValueError('coverage timestamps must be finite and non-negative')
    cutoff = now - lag * 3600.0
    settled_cost = 0.0
    seen = set()
    for event in events:
        if event.get('ev') != 'settle':
            continue
        if _ledger_event_ts(event, -1) > cutoff + 1e-9:
            continue
        key = _canonical_event(event)
        if key in seen:
            continue
        seen.add(key)
        payout = float(event['payout'])
        pnl = float(event['pnl'])
        settled_cost += max(0.0, payout - pnl)
    due_open = future_open = 0.0
    for pos in positions.values():
        cost = float(pos.get('yes_cost') or 0.0) + float(pos.get('no_cost') or 0.0)
        end = carry_gate.epoch_iso(pos.get('end'))
        if end is None or end + grace <= cutoff:
            due_open += cost
        else:
            future_open += cost
    denom = settled_cost + due_open
    available = denom > 1e-9
    return dict(settled_cost=settled_cost, due_open_cost=due_open,
                future_open_cost=future_open,
                coverage_evidence_cost=denom,
                coverage_available=available,
                coverage=(settled_cost / denom if available else 0.0))


def _quote_snapshot_peaks(state):
    positions = {
        cond: dict(pos) for cond, pos in (state.get('positions') or {}).items()
        if isinstance(pos, dict)}
    active = [iv for iv in (state.get('intervals') or [])
              if isinstance(iv, dict) and iv.get('t1') is None]
    for iv in active:
        cond, leg = iv.get('cond'), iv.get('leg')
        if not isinstance(cond, str) or leg not in ('yes', 'no'):
            continue
        pos = positions.setdefault(
            cond, dict(yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
        size = _finite_number(iv.get('remaining'), 'active quote remaining',
                              minimum=0.0)
        price = _finite_number(iv.get('price'), 'active quote price',
                               minimum=0.0, maximum=1.0)
        pos[leg] = float(pos.get(leg) or 0.0) + size
        pos[leg + '_cost'] = float(pos.get(leg + '_cost') or 0.0) + size * price
        book = ((state.get('_books_last') or {}).get(cond) or {})
        if not pos.get('slug') and book.get('slug'):
            pos['slug'] = book['slug']
    city_costs, event_costs = {}, {}
    total = residual = 0.0
    for pos in positions.values():
        y, n = float(pos.get('yes') or 0.0), float(pos.get('no') or 0.0)
        yc = float(pos.get('yes_cost') or 0.0)
        nc = float(pos.get('no_cost') or 0.0)
        cost = yc + nc
        total += cost
        if y > n + 1e-12:
            residual += (y - n) * (yc / y if y > 1e-12 else 0.0)
        elif n > y + 1e-12:
            residual += (n - y) * (nc / n if n > 1e-12 else 0.0)
        slug = pos.get('slug') or ''
        match = CITY_RE.search(slug)
        city = match.group(1) if match else '?'
        event = carry_gate.event_key(slug)
        city_costs[city] = city_costs.get(city, 0.0) + cost
        event_costs[event] = event_costs.get(event, 0.0) + cost
    return dict(
        peak_quotes=len({iv.get('cond') for iv in active
                         if isinstance(iv.get('cond'), str)}),
        peak_quoted_cost=sum(
            float(iv.get('price') or 0.0) * float(iv.get('remaining') or 0.0)
            for iv in active),
        peak_open_exposure=total,
        peak_residual_exposure=residual,
        peak_city_cost=max(city_costs.values(), default=0.0),
        peak_event_cost=max(event_costs.values(), default=0.0),
    )


def quote_audit_metrics(state, state_sha256, since, cutoff,
                        max_gap_seconds, required, audit_events=(),
                        terminal=False):
    """Validate quote-time caps from the append-only audit chain and state."""
    audit = state.get('quote_audit') if isinstance(state, dict) else None
    require_timeline = required and cutoff >= since
    empty_result = dict(
        audited_peak_quotes=None, audited_peak_quoted_cost=None,
        audited_peak_open_exposure=None, audited_peak_residual=None,
        audited_peak_city_cost=None, audited_peak_event_cost=None,
        quote_audit_first_ts=None, quote_audit_last_ts=None,
        quote_audit_cycles=None, quote_audit_state_sha256=state_sha256)
    if audit is None:
        if require_timeline:
            raise ValueError('state.quote_audit is missing for formal evaluation')
        return empty_result
    if (not isinstance(audit, dict)
            or isinstance(audit.get('version'), bool)
            or not isinstance(audit.get('version'), int)
            or audit.get('version') != 1):
        raise ValueError('state.quote_audit is invalid')
    peak_keys = (
        'peak_quoted_cost', 'peak_open_exposure',
        'peak_residual_exposure', 'peak_city_cost', 'peak_event_cost')
    state_peaks = {}
    state_peak_quotes = audit.get('peak_quotes')
    if (isinstance(state_peak_quotes, bool)
            or not isinstance(state_peak_quotes, int)
            or state_peak_quotes < 0):
        raise ValueError('quote audit peak_quotes is invalid')
    state_peaks['peak_quotes'] = state_peak_quotes
    for key in peak_keys:
        state_peaks[key] = _finite_number(
            audit.get(key), f'quote audit {key}', minimum=0.0)
    state_first = _finite_number(audit.get('first_ts'), 'quote audit first_ts',
                                 minimum=0.0)
    state_last = _finite_number(audit.get('last_ts'), 'quote audit last_ts',
                                minimum=0.0)
    state_cycles = audit.get('cycles')
    if (isinstance(state_cycles, bool) or not isinstance(state_cycles, int)
            or state_cycles < 1):
        raise ValueError('quote audit cycles is invalid')
    if state_last < state_first - 1e-9:
        raise ValueError('quote audit timestamps are reversed')

    # The current state may be post-cutoff, but cumulative peaks must always
    # cover the active intervals visible in that same state snapshot.
    snapshot = _quote_snapshot_peaks(state)
    for key in ('peak_quotes',) + peak_keys:
        if state_peaks[key] + 1e-9 < snapshot[key]:
            raise ValueError(f'quote audit {key} is below active state')

    history_all = [event for event in audit_events
                   if event.get('ev') == QUOTE_AUDIT_EV]
    if require_timeline and not history_all:
        raise ValueError('quote audit ledger history is missing')
    full_maxima = {'peak_quotes': 0}
    full_maxima.update({key: 0.0 for key in peak_keys})
    previous_hash = QUOTE_AUDIT_GENESIS_SHA256
    previous_cycle = 0
    previous_ts = None
    for index, event in enumerate(history_all):
        event_ts = _ledger_event_ts(event, index)
        if event.get('prev_sha256') != previous_hash:
            raise ValueError('quote audit hash chain is broken')
        cycle = _positive_int(event.get('cycle'), 'quote audit cycle')
        if cycle < previous_cycle:
            raise ValueError('quote audit cycles regress')
        previous_cycle = cycle
        if previous_ts is not None and event_ts < previous_ts - 1e-9:
            raise ValueError('quote audit timestamps regress')
        previous_ts = event_ts
        full_maxima['peak_quotes'] = max(
            full_maxima['peak_quotes'], event.get('peak_quotes'))
        for key in peak_keys:
            value = _number(event, key, index, minimum=0.0)
            if value + 1e-9 < full_maxima[key]:
                raise ValueError(f'quote audit {key} regresses')
            full_maxima[key] = value
        previous_hash = event.get('record_sha256')
    if history_all:
        if audit.get('last_event_sha256') != previous_hash:
            raise ValueError('state.quote_audit does not match audit chain')
        if (state_first > _ledger_event_ts(history_all[0], 0) + 1e-9
                or state_last + 1e-9 < _ledger_event_ts(
                    history_all[-1], len(history_all) - 1)
                or state_cycles < previous_cycle):
            raise ValueError('state.quote_audit lags ledger history')
        for key in ('peak_quotes',) + peak_keys:
            if state_peaks[key] + 1e-9 < full_maxima[key]:
                raise ValueError(f'state.quote_audit {key} lags ledger history')
            if state_peaks[key] > full_maxima[key] + 1e-9:
                raise ValueError(
                    f'state.quote_audit {key} exceeds audit history peak')

    history = [event for event in history_all
               if _ledger_event_ts(event, -1) <= cutoff + 1e-9]
    if require_timeline and not history:
        raise ValueError('quote audit has no record at or before cutoff')
    if not history:
        # A non-required audit must still use only observations at or before
        # the cutoff.  Never substitute the current state's cumulative maxima.
        return dict(empty_result)
    maxima = {'peak_quotes': 0}
    maxima.update({key: 0.0 for key in peak_keys})
    for index, event in enumerate(history):
        maxima['peak_quotes'] = max(
            maxima['peak_quotes'], event.get('peak_quotes'))
        for key in peak_keys:
            maxima[key] = max(
                maxima[key], _number(event, key, index, minimum=0.0))
    # The active state snapshot must be covered by the cutoff-filtered
    # history, not merely by a later cumulative state maximum.  Otherwise a
    # post-cutoff quote burst could be compared against a zero cutoff audit.
    for key in ('peak_quotes',) + peak_keys:
        if maxima[key] + 1e-9 < snapshot[key]:
            raise ValueError(
                f'quote audit cutoff history {key} is below active state')
    first = _ledger_event_ts(history[0], 0)
    last = _ledger_event_ts(history[-1], len(history) - 1)
    cycles = _positive_int(history[-1].get('cycle'), 'quote audit cycle')
    if terminal:
        if (abs(first - state_first) > 1e-9
                or abs(last - state_last) > 1e-9
                or cycles != state_cycles):
            raise ValueError(
                'terminal quote audit cutoff history does not match state')
        for key in ('peak_quotes',) + peak_keys:
            if abs(maxima[key] - state_peaks[key]) > 1e-9:
                raise ValueError(
                    f'terminal quote audit {key} does not match state')

    if require_timeline:
        if first < since - 1.0 or first > since + MAX_START_SKEW_SECONDS:
            raise ValueError('quote audit does not begin at study inception')
        if last < cutoff - float(max_gap_seconds) - 1e-9:
            raise ValueError('quote audit is stale at the study cutoff')
        cursor = max(since, first)
        for event in history:
            event_ts = _ledger_event_ts(event, -1)
            if event_ts - cursor > float(max_gap_seconds) + 1e-9:
                raise ValueError('quote audit has a continuity gap')
            cursor = max(cursor, event_ts)
        if cutoff - cursor > float(max_gap_seconds) + 1e-9:
            raise ValueError('quote audit has a terminal continuity gap')
    return dict(
        audited_peak_quotes=maxima['peak_quotes'],
        audited_peak_quoted_cost=maxima['peak_quoted_cost'],
        audited_peak_open_exposure=maxima['peak_open_exposure'],
        audited_peak_residual=maxima['peak_residual_exposure'],
        audited_peak_city_cost=maxima['peak_city_cost'],
        audited_peak_event_cost=maxima['peak_event_cost'],
        quote_audit_first_ts=first, quote_audit_last_ts=last,
        quote_audit_cycles=cycles, quote_audit_state_sha256=state_sha256,
    )


def ledger_daily_and_cohort_stats(events, metadata=None, require_metadata=True):
    """Daily/cohort/event attribution using booking ts and event metadata."""
    def blank():
        return dict(events=0, fills=0, buy=0.0, shares=0.0,
                    merge=0.0, settle=0.0, flatten=0.0, n_real=0)

    days, cohorts, event_rows = {}, {}, {}
    for event in events:
        typ = event.get('ev')
        if typ == QUOTE_AUDIT_EV:
            continue
        ts = _ledger_event_ts(event, -1)
        meta = (metadata or {}).get(event.get('cond')) or {}
        slug = event.get('slug') or meta.get('slug')
        end = event.get('end') or meta.get('end')
        if require_metadata and (not slug or not end):
            raise ValueError('event is missing slug/end metadata')
        slug = slug or event.get('cond') or '?'
        end = end or '?'
        day = dt.datetime.fromtimestamp(
            ts, dt.timezone.utc).strftime('%Y-%m-%d')
        cohort = end[:10]
        event_key = carry_gate.event_key(slug)
        for bucket, key in ((days, day), (cohorts, cohort),
                            (event_rows, event_key)):
            row = bucket.setdefault(key, blank())
            row['events'] += 1
        if typ in PURCHASE_EVS:
            size = float(event['size'])
            price = float(event['price'])
            for row in (days[day], cohorts[cohort], event_rows[event_key]):
                row['fills'] += 1
                row['shares'] += size
                row['buy'] += size * price
        else:
            value = float(event['gain'] if typ == 'merge' else event['pnl'])
            key = 'merge' if typ == 'merge' else (
                'settle' if typ == 'settle' else 'flatten')
            for row in (days[day], cohorts[cohort], event_rows[event_key]):
                row[key] += value
                row['n_real'] += 1
    for bucket in (days, cohorts, event_rows):
        for row in bucket.values():
            row['realized'] = row['merge'] + row['settle'] + row['flatten']
            row['unit_c'] = (row['realized'] / row['shares'] * 100.0
                             if row['shares'] > 0 else 0.0)
    realized_days = {k: v for k, v in days.items() if v['n_real']}
    realized_cohorts = {k: v for k, v in cohorts.items() if v['n_real']}
    realized_events = {k: v for k, v in event_rows.items() if v['n_real']}
    event_realized = [row['realized'] for row in realized_events.values()]
    net_event_profit = sum(event_realized)
    positive = [value for value in event_realized if value > 0]
    top_share = (max(positive) / net_event_profit
                 if positive and net_event_profit > 1e-9 else 0.0)
    return dict(
        active_days=len(days), realized_days=len(realized_days),
        pos_days=sum(row['realized'] > 0 for row in realized_days.values()),
        pos_day_frac=(sum(row['realized'] > 0 for row in realized_days.values())
                      / len(realized_days) if realized_days else 0.0),
        worst_day=min((row['realized'] for row in realized_days.values()),
                      default=0.0),
        best_day=max((row['realized'] for row in realized_days.values()),
                     default=0.0),
        cohorts=len(cohorts), realized_cohorts=len(realized_cohorts),
        pos_cohorts=sum(row['realized'] > 0
                        for row in realized_cohorts.values()),
        pos_cohort_frac=(sum(row['realized'] > 0
                             for row in realized_cohorts.values())
                         / len(realized_cohorts) if realized_cohorts else 0.0),
        worst_cohort=min((row['realized'] for row in realized_cohorts.values()),
                         default=0.0),
        best_cohort=max((row['realized'] for row in realized_cohorts.values()),
                        default=0.0),
        events=len(event_rows), realized_events=len(realized_events),
        pos_events=sum(row['realized'] > 0 for row in realized_events.values()),
        pos_event_frac=(sum(row['realized'] > 0
                            for row in realized_events.values())
                        / len(realized_events) if realized_events else 0.0),
        worst_event=min((row['realized'] for row in realized_events.values()),
                        default=0.0),
        best_event=max((row['realized'] for row in realized_events.values()),
                       default=0.0),
        top_event_profit_share=top_share,
    )


def _validate_fresh_start(state, since, all_events, require_fresh_start,
                          events_size=None):
    if not require_fresh_start:
        return None
    raw = state.get('started') if isinstance(state, dict) else None
    if isinstance(raw, bool):
        raise ValueError('state.started is invalid for a fresh study')
    try:
        started = float(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('state.started is missing for a fresh study') from exc
    if not math.isfinite(started) or started <= 0:
        raise ValueError('state.started is invalid for a fresh study')
    if started < float(since) - 1.0:
        raise ValueError('state.started predates the preregistered window')
    if started > float(since) + MAX_START_SKEW_SECONDS:
        raise ValueError('state.started is too late for a fresh study inception')
    committed = state.get('ev_size')
    if (not isinstance(committed, int) or isinstance(committed, bool)
            or committed < 0):
        raise ValueError('state.ev_size is missing for a fresh study inception')
    if events_size is not None and int(events_size) > 0 and committed == 0:
        raise ValueError('state.ev_size does not commit inception history')
    if events_size is not None and int(events_size) < committed:
        raise ValueError('event ledger is missing committed inception history')
    for index, event in enumerate(all_events):
        if _ledger_event_ts(event, index) < started - 1.0:
            raise ValueError('event ledger predates state.started inception')
    return started


def _state_position_values(row, label):
    if not isinstance(row, dict):
        raise ValueError(f'{label} position is not an object')
    out = {}
    for key in ('yes', 'no', 'yes_cost', 'no_cost'):
        raw = row.get(key, 0.0)
        if isinstance(raw, bool):
            raise ValueError(f'{label} position {key} is invalid')
        try:
            value = float(raw)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{label} position {key} is invalid') from exc
        if not math.isfinite(value) or value < 0:
            raise ValueError(f'{label} position {key} is invalid')
        out[key] = value
    return out


def _reconcile_state_positions(state, replay_positions):
    """Require state.positions to equal the booking-time replay at cutoff."""
    if not isinstance(state, dict):
        raise ValueError('state is not an object')
    state_rows = state.get('positions')
    if state_rows is None:
        state_rows = {}
    if not isinstance(state_rows, dict):
        raise ValueError('state.positions is not an object')
    if not isinstance(replay_positions, dict):
        raise ValueError('replay positions are not an object')

    def active_rows(rows, label):
        active = {}
        for cond, row in rows.items():
            if not isinstance(cond, str) or not cond:
                raise ValueError(f'{label} position has invalid conditionId')
            values = _state_position_values(row, f'{label} {cond}')
            if any(value > 0 for value in values.values()):
                active[cond] = values
        return active

    state_active = active_rows(state_rows, 'state.positions')
    replay_active = active_rows(replay_positions, 'replay')
    missing = sorted(set(replay_active) - set(state_active))
    extra = sorted(set(state_active) - set(replay_active))
    if missing:
        raise ValueError(
            f'state.positions missing replayed position {missing[0]}')
    if extra:
        raise ValueError(
            f'state.positions has extra position {extra[0]}')
    for cond in sorted(state_active):
        for key in ('yes', 'no', 'yes_cost', 'no_cost'):
            if abs(state_active[cond][key] - replay_active[cond][key]) > (
                    POSITION_RECONCILIATION_TOLERANCE):
                raise ValueError(
                    f'state.positions {cond}.{key} does not match replay')


def collect_metrics(state_dir, since, cap, now=None, markout_path=None,
                    settle_lag_hours=0.0, deadline=None, heartbeat_path=None,
                    max_gap_seconds=300.0, require_metadata=True,
                    require_fresh_start=True,
                    expected_markout_horizons=MARKOUT_HORIZONS,
                    expected_markout_slack=MARKOUT_SLACK,
                    hard_limits=None, books_path=None,
                    empty_books_path=None,
                    expected_state_config_sha256=None,
                    expected_state_sha256=None,
                    expected_markout_sha256=None,
                    expected_code_sha256=None):
    """Compute every target verdict input from the cutoff booking-time ledger.

    ``fills`` is the count of unique purchase executions: ``fill``,
    ``complete`` and ``complete_naked``.  The markout sample-coverage
    denominator is the same unique purchase set.
    """
    since = _finite_number(since, 'since', minimum=0.0)
    cap = _finite_number(cap, 'cap', minimum=0.0)
    settle_lag_hours = _finite_number(
        settle_lag_hours, 'settle_lag_hours', minimum=0.0)
    if cap <= 0:
        raise ValueError('cap must be positive')
    deadline = (since + 30.0 * 86400.0 if deadline is None
                else _finite_number(deadline, 'deadline'))
    if deadline <= since:
        raise ValueError('deadline must be later than since')
    wall_now = dt.datetime.now(dt.timezone.utc).timestamp()
    actual_now = (wall_now if now is None
                  else _finite_number(now, 'now'))
    if actual_now > wall_now + 1.0:
        raise ValueError('now/cutoff cannot be in the future')
    cutoff = min(actual_now, deadline)
    state_path = os.path.join(state_dir, 'state.json')
    if not os.path.exists(state_path):
        raise FileNotFoundError(state_path)
    state, state_sha256 = _load_json_file_once(state_path, 'state.json')
    if not isinstance(state, dict):
        raise ValueError('state.json is not an object')
    events_path = os.path.join(state_dir, 'events.jsonl')
    if not os.path.exists(events_path):
        raise FileNotFoundError(events_path)
    raw_events, raw_bytes = load_complete_ledger(state_dir)
    source_sha = hashlib.sha256(raw_bytes).hexdigest()
    if file_sha256(events_path) != source_sha:
        raise ValueError('event ledger changed while being read')
    quote_audit_file = os.path.join(state_dir, 'quote_audit.jsonl')
    quote_audit_exists = os.path.exists(quote_audit_file)
    quote_audit_events, quote_audit_bytes = load_quote_audit(
        quote_audit_file)
    quote_audit_sha = hashlib.sha256(quote_audit_bytes).hexdigest()
    validate_ledger_events(raw_events, require_metadata=require_metadata)
    events_size = len(raw_bytes)
    started = _validate_fresh_start(
        state, since, raw_events, require_fresh_start,
        events_size=events_size)
    if (require_fresh_start and cutoff >= deadline - 1e-9
            and state.get('ev_size') != events_size):
        raise ValueError('event ledger has uncommitted rows at the study cutoff')
    if require_fresh_start and cutoff >= deadline - 1e-9:
        post_deadline = [
            event for index, event in enumerate(raw_events)
            if _ledger_event_ts(event, index) > cutoff + 1e-9]
        if post_deadline:
            raise ValueError('event ledger contains rows after the study deadline')
    config = state.get('config') if isinstance(state, dict) else None
    if config is None:
        config = {}
    if not isinstance(config, dict):
        raise ValueError('state.config is not an object')
    actual_config_sha256 = config_sha256(config)
    if (expected_state_config_sha256 is not None
            and actual_config_sha256 != expected_state_config_sha256):
        raise ValueError('state.config hash does not match verified config')
    if (expected_state_sha256 is not None
            and state_sha256 != expected_state_sha256):
        raise ValueError('state.json hash does not match verified state')
    limits = _validate_hard_limits(hard_limits, cap)
    require_config_limits = hard_limits is not None
    configured_max_exposure = _config_limit(
        config,
        (('exposure',), ('max_exposure',), ('combined', 'max_exposure'),
         ('q', 'max_exposure'), ('low', 'max_exposure')),
        cap, 'configured max exposure', required=require_config_limits)
    configured_max_quotes = _config_limit(
        config,
        (('max_quotes',), ('combined', 'max_quotes'),
         ('q', 'max_quotes'), ('low', 'max_quotes')),
        int(limits['max_quotes']), 'configured max quotes', integer=True,
        required=require_config_limits)
    configured_max_residual = _config_limit(
        config,
        (('max_residual_exposure',), ('combined', 'max_residual_exposure'),
         ('q', 'max_residual_exposure'), ('low', 'max_residual_exposure')),
        float(limits['residual_peak_usd']), 'configured max residual',
        required=require_config_limits,
    )
    formal_events = (_bind_formal_event_metadata(raw_events, state)
                     if require_metadata else raw_events)
    selected_purchases, unique_purchases = _purchase_event_counts(
        formal_events, since, cutoff)
    raw_cutoff_events = _ledger_events_until(
        formal_events, cutoff, require_metadata=require_metadata)
    all_events = _dedupe_events(formal_events)
    cutoff_events = _ledger_events_until(
        all_events, cutoff, require_metadata=require_metadata)
    events = _ledger_events_since(
        cutoff_events, since, require_metadata=require_metadata)
    risk = replay_risk_at(
        cutoff_events, cutoff,
        None if require_metadata else state,
        require_metadata=require_metadata)
    if require_metadata:
        _reconcile_state_positions(state, risk['positions'])
    risk.pop('positions')
    coverage_cutoff = max(0.0, cutoff - settle_lag_hours * 3600.0)
    coverage_events = _ledger_events_until(
        cutoff_events, coverage_cutoff, require_metadata=require_metadata)
    coverage_positions = replay_state_at(
        coverage_events, coverage_cutoff,
        None if require_metadata else state,
        require_metadata=require_metadata)
    coverage = settlement_coverage(
        coverage_positions, coverage_events, cutoff,
        settle_lag_hours=settle_lag_hours)
    coverage['coverage_evidence_ok'] = (
        coverage['coverage_evidence_cost'] + 1e-9
        >= cap * MIN_COVERAGE_EVIDENCE_FRACTION)
    opening_cutoff = min(since, cutoff)
    opening_events = [event for event in all_events
                      if _ledger_event_ts(event, -1) < opening_cutoff]
    opening_positions = replay_state_at(
        opening_events, opening_cutoff,
        None if require_metadata else state,
        require_metadata=require_metadata)
    opening_shares = sum(float(pos.get('yes') or 0.0)
                         + float(pos.get('no') or 0.0)
                         for pos in opening_positions.values())
    opening_cost = sum(float(pos.get('yes_cost') or 0.0)
                       + float(pos.get('no_cost') or 0.0)
                       for pos in opening_positions.values())
    if require_fresh_start and cutoff >= since and opening_positions:
        raise ValueError('fresh study has opening inventory at since')

    purchases = [event for event in events if event.get('ev') in PURCHASE_EVS]
    buy = sum(float(event['size']) * float(event['price'])
              for event in purchases)
    buy_sh = sum(float(event['size']) for event in purchases)
    realized = sum(float(event['gain'] if event.get('ev') == 'merge'
                         else event['pnl'])
                   for event in events if event.get('ev') in REDUCTION_EVS)
    if require_fresh_start:
        state_cash = _finite_number(state.get('cash'), 'state cash')
        state_realized = _finite_number(
            state.get('realized'), 'state realized')
        if abs(state_realized - realized) > POSITION_RECONCILIATION_TOLERANCE:
            raise ValueError(
                'state.realized does not reconcile with ledger reductions')
        ledger_cash = realized - float(risk['open_cost'])
        cash_tolerance = max(
            POSITION_RECONCILIATION_TOLERANCE,
            abs(ledger_cash) * 1e-9)
        if abs(state_cash - ledger_cash) > cash_tolerance:
            raise ValueError(
                'state.cash does not reconcile with ledger cash flows')
    pair = pair_completion_stats(events)
    cash_stats = ledger_cash_drawdown_stats(events)
    settlement_stats = ledger_cash_drawdown_stats(
        events, settlement_only=True)
    daily = ledger_daily_and_cohort_stats(
        events, metadata=(_state_metadata(state)
                          if not require_metadata else None),
        require_metadata=require_metadata)
    heartbeat_path = heartbeat_path or os.path.join(
        'data/forward_h12/heartbeats',
        os.path.basename(os.path.normpath(state_dir)) + '.jsonl')
    if not isinstance(heartbeat_path, str) or not heartbeat_path:
        raise ValueError('heartbeat path is invalid')
    terminal_cutoff = cutoff >= deadline - 1e-9
    continuity = continuity_stats(
        heartbeat_path, since, cutoff, max_gap_seconds=max_gap_seconds,
        reject_after_until=terminal_cutoff)
    quote_audit = quote_audit_metrics(
        state, state_sha256, since, cutoff, max_gap_seconds,
        required=hard_limits is not None,
        audit_events=quote_audit_events, terminal=terminal_cutoff)
    quote_audit.update(
        quote_audit_path=os.path.abspath(quote_audit_file),
        quote_audit_sha256=quote_audit_sha,
        quote_audit_size=len(quote_audit_bytes),
        quote_audit_records=len(quote_audit_events),
    )
    if books_path is None:
        books_path = config.get('books_file') or 'data/tape/books.jsonl'
    if not isinstance(books_path, str) or not books_path:
        raise ValueError('books_path is invalid')
    if empty_books_path is None:
        root, ext = os.path.splitext(books_path)
        empty_books_path = root + '_empty' + ext
    if not isinstance(empty_books_path, str) or not empty_books_path:
        raise ValueError('empty_books_path is invalid')
    if markout_path:
        markout = load_markout(
            markout_path, since=since, cutoff=cutoff,
            source_events_sha256=source_sha,
            selected_purchases=selected_purchases,
            unique_purchases=unique_purchases,
            source_events_size=os.path.getsize(events_path),
            expected_horizons=expected_markout_horizons,
            expected_slack=expected_markout_slack,
            books_path=books_path, empty_books_path=empty_books_path,
            purchase_events=raw_cutoff_events,
            expected_markout_sha256=expected_markout_sha256,
            expected_code_sha256=expected_code_sha256)
    else:
        if expected_markout_sha256 is not None:
            raise ValueError('expected markout hash has no markout path')
        markout = dict(
            markout_10m_median=None, markout_1h_median=None,
            markout_10m_n=0, markout_1h_n=0,
            markout_sha256=None,
            markout_adverse_selection_sha256=None,
            markout_book_tape_module_sha256=None,
            markout_pmlib_module_sha256=None,
            markout_purchases=unique_purchases,
            markout_selected_purchases=selected_purchases,
            markout_source_events_sha256=source_sha,
            markout_observation_cap=(cutoff + max(expected_markout_horizons)
                                     + float(expected_markout_slack)),
        )
    fills = len(purchases)
    markout_10m_cov = (markout['markout_10m_n'] / unique_purchases
                       if unique_purchases else 0.0)
    markout_1h_cov = (markout['markout_1h_n'] / unique_purchases
                      if unique_purchases else 0.0)
    metrics = dict(
        name=os.path.basename(state_dir),
        cap=cap, settle_lag_hours=float(settle_lag_hours),
        fills=fills, fills_semantics='purchases_including_complete_v1',
        markout_denominator_semantics='unique_purchases_v1',
        buy=buy, buy_sh=buy_sh, realized=realized,
        opening_shares=opening_shares, opening_cost=opening_cost,
        edge_pct=(realized / (buy + opening_cost) * 100.0
                  if buy + opening_cost > 1e-9 else 0.0),
        unit_c=(realized / (buy_sh + opening_shares) * 100.0
                if buy_sh + opening_shares > 1e-9 else 0.0),
        maxdd=cash_stats['maxdd'], maxdd_realized=cash_stats['maxdd'],
        realized_peak=cash_stats['peak'], realized_min=cash_stats['min'],
        realized_loss_from_start=cash_stats['loss_from_start'],
        settlement_peak=settlement_stats['peak'],
        settlement_min=settlement_stats['min'],
        settlement_loss_from_start=settlement_stats['loss_from_start'],
        realized_cash_events=cash_stats['events'],
        settlement_cash_events=settlement_stats['events'],
        selected_purchases=selected_purchases,
        unique_purchases=unique_purchases,
        configured_max_exposure=configured_max_exposure,
        configured_max_quotes=configured_max_quotes,
        configured_max_residual=configured_max_residual,
        state_config_sha256=actual_config_sha256,
        source_events_sha256=source_sha,
        state_started_epoch=started,
        **pair, **risk, **coverage, **daily, **continuity, **quote_audit,
        **markout,
        markout_10m_coverage=markout_10m_cov,
        markout_1h_coverage=markout_1h_cov,
        window_complete=cutoff >= deadline - 1e-9,
        window_since_epoch=since,
        window_deadline_epoch=deadline,
        window_cutoff_epoch=cutoff,
        age_days=max(0.0, cutoff - since) / 86400.0,
    )
    if file_sha256(events_path) != source_sha:
        raise ValueError('event ledger changed during target evaluation')
    if file_sha256(state_path) != state_sha256:
        raise ValueError('state.json changed during target evaluation')
    if quote_audit_exists and file_sha256(quote_audit_file) != quote_audit_sha:
        raise ValueError('quote audit changed during target evaluation')
    return metrics


def validate_marker_request(prereg_path, as_of, verdict):
    if not prereg_path:
        raise ValueError('--write-marker requires --prereg')
    if as_of is not None and (
            verdict == 'PASS' or str(verdict).startswith('FAIL:')):
        raise ValueError('--as-of cannot write a terminal marker')


def validate_as_of(as_of_epoch, deadline_epoch, wall_now=None):
    """Refuse synthetic future cutoffs; they can turn WAIT into terminal data."""
    if as_of_epoch is None:
        return None
    as_of_epoch = _finite_number(as_of_epoch, 'as-of', minimum=0.0)
    deadline_epoch = _finite_number(deadline_epoch, 'deadline', minimum=0.0)
    wall_now = (dt.datetime.now(dt.timezone.utc).timestamp()
                if wall_now is None else _finite_number(wall_now, 'wall now'))
    if as_of_epoch > wall_now + 1.0:
        raise ValueError('--as-of cannot be in the future')
    if as_of_epoch > deadline_epoch + 1.0:
        raise ValueError('--as-of cannot exceed the fixed window deadline')
    return as_of_epoch


def _terminal_report_payload(metrics, *, verdict, gate_path, prereg_path,
                             state_path, markout_path, since,
                             expected_prereg_sha256=None):
    """Build the only report shape accepted by the formal marker writer."""
    if not isinstance(metrics, dict):
        raise ValueError('terminal report metrics must be an object')
    if verdict != 'PASS' and not str(verdict).startswith('FAIL:'):
        raise ValueError('target gate marker requires a terminal PASS/FAIL verdict')
    for label, path in (
            ('gate', gate_path), ('prereg', prereg_path), ('state', state_path)):
        if not isinstance(path, str) or not os.path.isfile(path):
            raise ValueError(f'terminal report {label} file is missing')
    if markout_path is not None and not os.path.isfile(markout_path):
        raise ValueError('terminal report markout file is missing')
    prereg, prereg_sha256 = _load_json_file_once(
        prereg_path, 'terminal report prereg')
    if (expected_prereg_sha256 is not None
            and prereg_sha256 != expected_prereg_sha256):
        raise ValueError('terminal report prereg hash does not match evidence')
    if not isinstance(prereg, dict):
        raise ValueError('terminal report prereg is not an object')
    start_evidence = _load_start_record(
        prereg_path, prereg, expected_prereg_sha256=prereg_sha256)
    since_epoch = _parse_iso_epoch(since, 'terminal report since')
    if abs(start_evidence['started_epoch'] - since_epoch) > 1e-9:
        raise ValueError('terminal report start record time does not match since')
    state_sha256 = metrics.get('quote_audit_state_sha256')
    if not isinstance(state_sha256, str) or not re.fullmatch(
            r'[0-9a-f]{64}', state_sha256):
        state_sha256 = file_sha256(state_path)
    markout_sha256 = None
    if markout_path is not None:
        markout_sha256 = metrics.get('markout_sha256')
        if not isinstance(markout_sha256, str) or not re.fullmatch(
                r'[0-9a-f]{64}', markout_sha256):
            markout_sha256 = file_sha256(markout_path)
    return dict(
        schema_version=TERMINAL_REPORT_SCHEMA_VERSION,
        kind=TERMINAL_REPORT_KIND,
        verdict=verdict,
        since=str(since),
        gate_sha256=file_sha256(gate_path),
        prereg_sha256=prereg_sha256,
        start_record_path=start_evidence['path'],
        start_record_sha256=start_evidence['sha256'],
        preregistered_at=start_evidence['preregistered_at'],
        started_utc=start_evidence['started_utc'],
        state_sha256=state_sha256,
        markout_sha256=markout_sha256,
        metrics_sha256=carry_gate.pmlib.canonical_json_sha256(metrics),
        metrics=metrics,
    )


def _verify_terminal_report(report_path, prereg_path, state_path, markout_path,
                            name, verdict, since, metrics):
    """Validate report schema and immutable path/hash bindings."""
    if not isinstance(metrics, dict):
        raise ValueError('formal marker metrics must be an object')
    try:
        report, report_sha256 = _load_json_file_once(
            report_path, 'marker report')
        prereg, prereg_sha256 = _load_json_file_once(
            prereg_path, 'prereg')
    except (OSError, ValueError) as exc:
        raise ValueError(f'marker binding could not load report/prereg: {exc}') from exc
    if not isinstance(report, dict):
        raise ValueError('marker report is not an object')
    if not isinstance(prereg, dict):
        raise ValueError('marker prereg is not an object')
    start_evidence = _load_start_record(
        prereg_path, prereg, expected_prereg_sha256=prereg_sha256)
    if (isinstance(report.get('schema_version'), bool)
            or report.get('schema_version') != TERMINAL_REPORT_SCHEMA_VERSION):
        raise ValueError('marker report schema/binding is invalid')
    if report.get('kind') != TERMINAL_REPORT_KIND:
        raise ValueError('marker report kind/binding is invalid')
    if report.get('verdict') != verdict:
        raise ValueError('marker report verdict does not match marker')
    if str(report.get('since')) != str(since):
        raise ValueError('marker report since does not match marker')

    gate_sha256 = file_sha256(os.path.abspath(__file__))
    _state_bytes, state_sha256 = _read_bytes_once(state_path, 'state')
    markout_sha256 = (_read_bytes_once(markout_path, 'markout')[1]
                      if markout_path is not None else None)
    expected_bindings = dict(
        gate_sha256=gate_sha256, prereg_sha256=prereg_sha256,
        start_record_path=start_evidence['path'],
        start_record_sha256=start_evidence['sha256'],
        preregistered_at=start_evidence['preregistered_at'],
        started_utc=start_evidence['started_utc'],
        state_sha256=state_sha256, markout_sha256=markout_sha256)
    for key, expected in expected_bindings.items():
        if report.get(key) != expected:
            raise ValueError(f'marker report {key} binding mismatch')
    if prereg.get('gate_sha256') != gate_sha256:
        raise ValueError('marker prereg gate hash does not match evaluator')
    if prereg.get('name') != name:
        raise ValueError('marker name does not match prereg')
    if report.get('metrics') != metrics:
        raise ValueError('marker report metrics do not match supplied metrics')
    if report.get('metrics_sha256') != carry_gate.pmlib.canonical_json_sha256(
            report.get('metrics')):
        raise ValueError('marker report metrics binding/hash mismatch')
    metric_state_sha256 = metrics.get('quote_audit_state_sha256')
    if (metric_state_sha256 is not None
            and metric_state_sha256 != state_sha256):
        raise ValueError('marker metrics state hash does not match verified state')
    metric_markout_sha256 = metrics.get('markout_sha256')
    if markout_path is not None:
        if (not isinstance(metric_markout_sha256, str)
                or metric_markout_sha256 != markout_sha256):
            raise ValueError(
                'marker metrics markout hash does not match verified markout')
    elif metric_markout_sha256 is not None:
        raise ValueError('marker metrics contain markout hash without file')
    evidence = dict(
        report_sha256=report_sha256,
        prereg_sha256=prereg_sha256,
        state_sha256=state_sha256,
        markout_sha256=markout_sha256,
        gate_sha256=gate_sha256,
    )
    return report, prereg, start_evidence, evidence


def _recompute_terminal_evaluation(prereg, prereg_path, state_path,
                                   markout_path, since, *,
                                   expected_prereg_sha256=None,
                                   expected_markout_sha256=None,
                                   expected_state_sha256=None,
                                   expected_state_config_sha256=None,
                                   expected_start_record_path=None,
                                   expected_start_record_sha256=None):
    """Re-run prereg verification and the complete terminal metric computation."""
    if (not isinstance(expected_prereg_sha256, str)
            or not re.fullmatch(r'[0-9a-f]{64}', expected_prereg_sha256)):
        raise ValueError('recomputation requires the exact verified prereg hash')
    if not isinstance(expected_start_record_path, str) or not (
            expected_start_record_path):
        raise ValueError('recomputation requires the exact verified start path')
    if (not isinstance(expected_start_record_sha256, str)
            or not re.fullmatch(r'[0-9a-f]{64}', expected_start_record_sha256)):
        raise ValueError('recomputation requires the exact verified start hash')
    state_dir = os.path.dirname(os.path.abspath(state_path))
    deadline_text = str(prereg.get('deadline') or '')
    if str(since) != str(prereg.get('since') or ''):
        raise ValueError('marker recomputation since does not match prereg')
    try:
        thresholds = _validate_thresholds(prereg.get('gate_thresholds'))
        limits = _validate_hard_limits(prereg.get('hard_limits'))
        since_epoch = carry_gate.epoch_iso(str(prereg['since']))
        deadline_epoch = carry_gate.epoch_iso(deadline_text)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f'marker recomputation config is invalid: {exc}') from exc
    if since_epoch is None or deadline_epoch is None:
        raise ValueError('marker recomputation window is invalid')
    evaluation = dict(
        cap=prereg.get('cap'),
        settle_lag_hours=thresholds['settle_lag_hours'],
        max_gap_seconds=thresholds['max_heartbeat_gap_seconds'],
        min_markout_coverage=prereg.get('min_markout_coverage'),
        heartbeat_path=prereg.get('heartbeat_path'),
        quote_audit_path=prereg.get('quote_audit_path'),
        hard_limits=prereg.get('hard_limits'),
        gate_thresholds=prereg.get('gate_thresholds'),
        markout_since=prereg.get('markout_since'),
        markout_until=prereg.get('markout_until'),
        markout_horizons=prereg.get('markout_horizons'),
        markout_slack_seconds=prereg.get('markout_slack_seconds'),
    )
    verified = verify_prereg(
        prereg_path, state_dir, str(prereg['since']), deadline_text,
        evaluation=evaluation,
        expected_prereg_sha256=expected_prereg_sha256,
        expected_state_sha256=expected_state_sha256,
        expected_start_record_path=expected_start_record_path,
        expected_start_record_sha256=expected_start_record_sha256)
    if verified.get('verified_prereg_sha256') != expected_prereg_sha256:
        raise ValueError('recomputation prereg hash does not match evidence')
    verified_start_path = verified.get('start_record_path')
    if (not isinstance(verified_start_path, str) or not verified_start_path
            or os.path.realpath(os.path.abspath(verified_start_path))
            != os.path.realpath(os.path.abspath(expected_start_record_path))):
        raise ValueError('recomputation start path does not match evidence')
    if verified.get('start_record_sha256') != expected_start_record_sha256:
        raise ValueError('recomputation start hash does not match evidence')
    config = verified.get('config')
    if not isinstance(config, dict):
        raise ValueError('marker recomputation state config is missing')
    books_path = config.get('books_file')
    empty_books_path = config.get('empty_books_file')
    if not isinstance(books_path, str) or not books_path:
        raise ValueError('marker recomputation books_file is not bound')
    if not isinstance(empty_books_path, str) or not empty_books_path:
        raise ValueError('marker recomputation empty_books_file is not bound')
    verified_config_sha256 = verified.get('state_config_sha256')
    if expected_state_config_sha256 is None:
        expected_state_config_sha256 = verified_config_sha256
    if (not isinstance(expected_state_config_sha256, str)
            or verified_config_sha256 != expected_state_config_sha256):
        raise ValueError('recomputation config hash does not match evidence')
    recomputed = collect_metrics(
        state_dir, since=since_epoch, cap=verified['cap'],
        now=deadline_epoch, markout_path=markout_path,
        settle_lag_hours=thresholds['settle_lag_hours'],
        deadline=deadline_epoch,
        heartbeat_path=verified['heartbeat_path'],
        max_gap_seconds=thresholds['max_heartbeat_gap_seconds'],
        expected_markout_horizons=tuple(verified['markout_horizons']),
        expected_markout_slack=verified['markout_slack_seconds'],
        hard_limits=limits, books_path=books_path,
        empty_books_path=empty_books_path,
        expected_state_config_sha256=expected_state_config_sha256,
        expected_state_sha256=(expected_state_sha256
                               if expected_state_sha256 is not None
                               else verified['state_sha256']),
        expected_markout_sha256=expected_markout_sha256,
        expected_code_sha256=verified.get('code_sha256'))
    recomputed_verdict = target_verdict(
        recomputed, thresholds=thresholds, hard_limits=limits)
    return recomputed, recomputed_verdict


def _write_fail_marker_atomic_for_test(out_dir, name, report_path, since,
                                       metrics):
    """Atomic test helper that can write a FAIL marker, never a PASS marker."""
    verdict = 'FAIL:data'
    if (not isinstance(name, str) or not name or name in ('.', '..')
            or os.path.basename(name) != name):
        raise ValueError('marker name must be one safe path component')
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.join(out_dir, name + '_30d')
    path = base + '.fail'
    payload = dict(
        verdict=verdict,
        report=os.path.abspath(report_path) if report_path else None,
        report_sha256=(file_sha256(report_path)
                       if report_path and os.path.isfile(report_path) else None),
        since=since, generated_utc=dt.datetime.now(
            dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        metrics=metrics,
    )
    import fcntl
    lock_path = base + '.lock'
    with MARKER_THREAD_LOCK:
        with open(lock_path, 'a+') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                for existing in ('.pass', '.fail'):
                    if os.path.exists(base + existing):
                        raise FileExistsError(base + existing)
                tmp = None
                try:
                    with tempfile.NamedTemporaryFile(
                            'w', dir=out_dir, prefix=f'.{name}.', suffix='.tmp',
                            delete=False) as fh:
                        tmp = fh.name
                        json.dump(payload, fh, indent=1, sort_keys=True,
                                  allow_nan=False)
                        fh.flush()
                        os.fsync(fh.fileno())
                    os.link(tmp, path)
                finally:
                    if tmp and os.path.exists(tmp):
                        os.unlink(tmp)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return path


def _marker_tape_path(config, key):
    value = config.get(key) if isinstance(config, dict) else None
    if not isinstance(value, str) or not value:
        raise ValueError(f'marker state config {key} is not bound')
    return os.path.abspath(value if os.path.isabs(value)
                           else os.path.join(REPO_ROOT, value))


def write_marker(out_dir, name, verdict, report_path, since, metrics,
                 prereg_path=None, markout_path=None, state_path=None,
                 *, before_commit=None):
    if verdict != 'PASS' and not str(verdict).startswith('FAIL:'):
        raise ValueError('target gate marker requires a terminal PASS/FAIL verdict')
    missing = [
        label for label, path in (
            ('prereg', prereg_path), ('report', report_path),
            ('state', state_path)) if not path]
    if missing:
        raise ValueError(
            'formal target marker requires prereg, report, and state paths: '
            + ', '.join(missing))
    for label, path in (
            ('prereg', prereg_path), ('report', report_path),
            ('state', state_path)):
        if not os.path.isfile(path):
            raise ValueError(f'marker {label} file is missing')
    if markout_path is not None and not os.path.isfile(markout_path):
        raise ValueError('marker markout file is missing')
    if before_commit is not None and not callable(before_commit):
        raise ValueError('marker before_commit hook must be callable')

    report, prereg, start_evidence, verified_evidence = _verify_terminal_report(
        report_path, prereg_path, state_path, markout_path,
        name, verdict, since, metrics)
    recomputed, recomputed_verdict = _recompute_terminal_evaluation(
        prereg, prereg_path, state_path, markout_path, since,
        expected_prereg_sha256=verified_evidence['prereg_sha256'],
        expected_markout_sha256=verified_evidence['markout_sha256'],
        expected_state_sha256=verified_evidence['state_sha256'],
        expected_state_config_sha256=prereg.get('state_config_sha256'),
        expected_start_record_path=start_evidence['path'],
        expected_start_record_sha256=start_evidence['sha256'])
    if recomputed_verdict != verdict:
        raise ValueError(
            'marker request verdict does not match recomputed terminal verdict: '
            f'{recomputed_verdict}')
    recomputed_sha = carry_gate.pmlib.canonical_json_sha256(recomputed)
    if (report.get('metrics') != recomputed
            or metrics != recomputed
            or report.get('metrics_sha256') != recomputed_sha):
        raise ValueError(
            'marker supplied metrics do not match recomputed terminal metrics')
    state_sha256 = recomputed.get('quote_audit_state_sha256')
    if (not isinstance(state_sha256, str)
            or not re.fullmatch(r'[0-9a-f]{64}', state_sha256)):
        raise ValueError('marker recomputed state hash is missing')
    if report.get('state_sha256') != state_sha256:
        raise ValueError(
            'marker report state hash does not match recomputed state hash')
    if verified_evidence['state_sha256'] != state_sha256:
        raise ValueError(
            'marker verified state hash does not match recomputed state hash')
    config = prereg.get('config')
    book_tape_sha256 = recomputed.get('markout_book_tape_sha256')
    empty_books_sha256 = recomputed.get('markout_empty_books_sha256')
    has_book_tape = bool(
        isinstance(book_tape_sha256, str)
        and re.fullmatch(r'[0-9a-f]{64}', book_tape_sha256))
    has_empty_books = bool(
        isinstance(empty_books_sha256, str)
        and re.fullmatch(r'[0-9a-f]{64}', empty_books_sha256))
    if has_book_tape != has_empty_books:
        raise ValueError('marker markout tape hashes are internally incomplete')
    markout_samples = int(recomputed.get('markout_10m_n') or 0) + int(
        recomputed.get('markout_1h_n') or 0)
    require_tapes = recomputed_verdict == 'PASS' or markout_samples > 0
    if require_tapes and not has_book_tape:
        raise ValueError('marker markout tape hashes are missing from recomputation')
    if has_book_tape:
        book_tape_path = _marker_tape_path(config, 'books_file')
        empty_books_path = _marker_tape_path(config, 'empty_books_file')
    else:
        book_tape_path = empty_books_path = None

    report_sha256 = verified_evidence['report_sha256']
    prereg_sha256 = verified_evidence['prereg_sha256']
    markout_sha256 = verified_evidence['markout_sha256']
    payload = dict(
        verdict=recomputed_verdict, report=os.path.abspath(report_path),
        report_sha256=report_sha256, prereg_sha256=prereg_sha256,
        markout_sha256=markout_sha256, state_sha256=state_sha256,
        gate_sha256=verified_evidence['gate_sha256'],
        source_events_sha256=recomputed.get('source_events_sha256'),
        heartbeat_sha256=recomputed.get('heartbeat_sha256'),
        quote_audit_sha256=recomputed.get('quote_audit_sha256'),
        start_record_path=start_evidence['path'],
        start_record_sha256=start_evidence['sha256'],
        preregistered_at=start_evidence['preregistered_at'],
        started_utc=start_evidence['started_utc'],
        markout_book_tape_path=book_tape_path,
        markout_book_tape_sha256=book_tape_sha256,
        markout_empty_books_path=empty_books_path,
        markout_empty_books_sha256=empty_books_sha256,
        markout_adverse_selection_sha256=recomputed.get(
            'markout_adverse_selection_sha256'),
        markout_book_tape_module_sha256=recomputed.get(
            'markout_book_tape_module_sha256'),
        markout_pmlib_module_sha256=recomputed.get(
            'markout_pmlib_module_sha256'),
        recomputed_metrics_sha256=recomputed_sha,
        recomputed_verdict=recomputed_verdict,
        since=since, generated_utc=dt.datetime.now(
            dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        metrics=recomputed,
    )

    def assert_stable():
        checks = [
            (report_path, report_sha256), (prereg_path, prereg_sha256),
            (state_path, state_sha256),
            (start_evidence['path'], start_evidence['sha256'])]
        if markout_path is not None:
            checks.append((markout_path, markout_sha256))
        if has_book_tape:
            checks.append((book_tape_path, book_tape_sha256))
            checks.append((empty_books_path, empty_books_sha256))
        for path_key, sha_key in (
                ('heartbeat_path', 'heartbeat_sha256'),
                ('quote_audit_path', 'quote_audit_sha256')):
            path = recomputed.get(path_key)
            expected = recomputed.get(sha_key)
            if isinstance(path, str) and expected is not None:
                checks.append((path, expected))
        events_path = os.path.join(os.path.dirname(os.path.abspath(state_path)),
                                   'events.jsonl')
        checks.append((events_path, recomputed.get('source_events_sha256')))
        for path, expected in checks:
            if not isinstance(path, str) or expected is None:
                raise ValueError('marker recomputation evidence path is missing')
            if file_sha256(path) != expected:
                raise ValueError('marker input changed before atomic commit')

    os.makedirs(out_dir, exist_ok=True)
    base = os.path.join(out_dir, name + '_30d')
    path = base + ('.pass' if verdict == 'PASS' else '.fail')
    import fcntl
    lock_path = base + '.lock'
    with MARKER_THREAD_LOCK:
        with open(lock_path, 'a+') as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                for existing in ('.pass', '.fail'):
                    if os.path.exists(base + existing):
                        raise FileExistsError(base + existing)
                tmp = None
                try:
                    with tempfile.NamedTemporaryFile(
                            'w', dir=out_dir, prefix=f'.{name}.', suffix='.tmp',
                            delete=False) as fh:
                        tmp = fh.name
                        json.dump(payload, fh, indent=1, sort_keys=True,
                                  allow_nan=False)
                        fh.flush()
                        os.fsync(fh.fileno())
                    if before_commit is not None:
                        before_commit()
                    assert_stable()
                    os.link(tmp, path)
                finally:
                    if tmp and os.path.exists(tmp):
                        os.unlink(tmp)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('state_dir')
    ap.add_argument('--since', required=True)
    ap.add_argument('--deadline', default=None)
    ap.add_argument('--as-of', default=None)
    ap.add_argument('--heartbeat', default=None)
    ap.add_argument('--prereg', default=None)
    ap.add_argument('--max-gap-seconds', type=float, default=300.0)
    ap.add_argument('--markout', default=None)
    ap.add_argument('--cap', type=float, required=True)
    ap.add_argument('--settle-lag-hours', type=float, default=72.0)
    ap.add_argument('--json', default=None)
    ap.add_argument('--marker-dir', default='data/target_replication/gate')
    ap.add_argument('--name', default=None)
    ap.add_argument('--write-marker', action='store_true')
    ap.add_argument('--min-markout-coverage', type=float, default=0.80)
    args = ap.parse_args()
    if not args.prereg:
        raise SystemExit('--prereg is required for formal evaluation')
    if args.write_marker and not args.prereg:
        raise SystemExit('--write-marker requires --prereg')
    if args.write_marker and not args.json:
        raise SystemExit('--write-marker requires --json')
    since_epoch = carry_gate.epoch_iso(args.since)
    if since_epoch is None:
        raise SystemExit('--since must be YYYY-MM-DDTHH:MM:SSZ')
    deadline_epoch = (since_epoch + 30.0 * 86400.0 if args.deadline is None
                      else carry_gate.epoch_iso(args.deadline))
    if deadline_epoch is None or deadline_epoch <= since_epoch:
        raise SystemExit('--deadline must be a later YYYY-MM-DDTHH:MM:SSZ')
    deadline_text = dt.datetime.fromtimestamp(
        deadline_epoch, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    prereg = None
    hard_limits = None
    thresholds = None
    expected_state_sha256 = None
    expected_state_config_sha256 = None
    if args.prereg:
        try:
            prereg_probe = carry_gate.pmlib.load_json_strict(args.prereg)
        except (OSError, ValueError) as exc:
            raise SystemExit(f'REFUSED: prereg load failed: {exc}')
        if not isinstance(prereg_probe, dict):
            raise SystemExit('REFUSED: prereg is not an object')
        heartbeat_path = args.heartbeat or os.path.join(
            'data/forward_h12/heartbeats',
            os.path.basename(os.path.normpath(args.state_dir)) + '.jsonl')
        evaluation = dict(
            cap=args.cap,
            settle_lag_hours=args.settle_lag_hours,
            max_gap_seconds=args.max_gap_seconds,
            min_markout_coverage=args.min_markout_coverage,
            heartbeat_path=heartbeat_path,
            quote_audit_path=os.path.join(args.state_dir, 'quote_audit.jsonl'),
            hard_limits=prereg_probe.get('hard_limits'),
            gate_thresholds=prereg_probe.get('gate_thresholds'),
            markout_since=args.since,
            markout_until=deadline_text,
            markout_horizons=list(MARKOUT_HORIZONS),
            markout_slack_seconds=MARKOUT_SLACK,
        )
        try:
            prereg = verify_prereg(
                args.prereg, args.state_dir, args.since,
                deadline_text, evaluation=evaluation)
        except (OSError, ValueError) as exc:
            raise SystemExit(f'REFUSED: prereg verification failed: {exc}')
        prereg_name = prereg['name']
        if args.name is not None and args.name != prereg_name:
            raise SystemExit('REFUSED: --name does not match prereg name')
        hard_limits = prereg['hard_limits']
        thresholds = prereg['gate_thresholds']
        expected_state_sha256 = prereg['state_sha256']
        expected_state_config_sha256 = prereg['state_config_sha256']
        settle_lag_hours = float(thresholds['settle_lag_hours'])
        max_gap_seconds = float(thresholds['max_heartbeat_gap_seconds'])
    else:
        heartbeat_path = args.heartbeat
        settle_lag_hours = args.settle_lag_hours
        max_gap_seconds = args.max_gap_seconds
    as_of_epoch = (None if args.as_of is None
                   else carry_gate.epoch_iso(args.as_of))
    if args.as_of is not None and as_of_epoch is None:
        raise SystemExit('--as-of must be YYYY-MM-DDTHH:MM:SSZ')
    try:
        as_of_epoch = validate_as_of(as_of_epoch, deadline_epoch)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    expected_markout_sha256 = (file_sha256(args.markout)
                               if args.markout else None)
    metrics = collect_metrics(
        args.state_dir, since=since_epoch, now=as_of_epoch, cap=args.cap,
        markout_path=args.markout, settle_lag_hours=settle_lag_hours,
        deadline=deadline_epoch, heartbeat_path=heartbeat_path,
        max_gap_seconds=max_gap_seconds, hard_limits=hard_limits,
        expected_state_sha256=expected_state_sha256,
        expected_state_config_sha256=expected_state_config_sha256,
        expected_markout_sha256=expected_markout_sha256,
        expected_code_sha256=(prereg.get('code_sha256')
                              if prereg is not None else None),
    )
    verdict = target_verdict(
        metrics, min_markout_coverage=args.min_markout_coverage,
        thresholds=thresholds, hard_limits=hard_limits)
    print(f'{metrics["name"]}: {verdict}')
    print(f'  age={metrics["age_days"]:.1f}d fills={metrics["fills"]} '
          f'events={metrics["realized_events"]} realized=${metrics["realized"]:+.2f} '
          f'unit={metrics["unit_c"]:+.3f}c coverage={metrics["coverage"]:.1%}')
    print(f'  pair={metrics["pair_completion"]:.1%} '
          f'merge/share={metrics["merge_share"]:.1%} '
          f'pos_days={metrics["pos_days"]}/{metrics["realized_days"]} '
          f'top_event={metrics["top_event_profit_share"]:.1%}')
    def fmt_markout(value):
        return 'n/a' if not _finite(value) else f'{float(value):+.4f}'
    print(f'  window={metrics["age_days"]:.1f}d '
          f'cutoff={dt.datetime.fromtimestamp(metrics["window_cutoff_epoch"], dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")} '
          f'continuity={metrics["continuity_ok"]} '
          f'max_gap={metrics["max_gap_seconds"]}s')
    print(f'  residual=${metrics["residual_cost"]:.2f} '
          f'peak=${metrics["residual_peak"]:.2f} '
          f'max_city=${metrics["max_city_cost"]:.2f} '
          f'max_event=${metrics["max_event_cost"]:.2f} '
          f'markout10={fmt_markout(metrics["markout_10m_median"])} '
          f'markout1h={fmt_markout(metrics["markout_1h_median"])} '
          f'cov10={metrics["markout_10m_coverage"]:.1%} '
          f'cov1h={metrics["markout_1h_coverage"]:.1%}')
    if args.json:
        report = _terminal_report_payload(
            metrics, verdict=verdict,
            gate_path=os.path.abspath(__file__), prereg_path=args.prereg,
            state_path=os.path.join(args.state_dir, 'state.json'),
            markout_path=args.markout, since=args.since,
            expected_prereg_sha256=prereg.get('verified_prereg_sha256')
            if prereg is not None else None)
        with open(args.json, 'w') as fh:
            json.dump(report, fh, indent=1, sort_keys=True, allow_nan=False)
        print('wrote', args.json)
    if args.write_marker:
        try:
            validate_marker_request(args.prereg, args.as_of, verdict)
        except ValueError as exc:
            raise SystemExit(str(exc))
        if verdict == 'PASS' or verdict.startswith('FAIL:'):
            name = (prereg['name'] if prereg is not None else
                    args.name or os.path.basename(os.path.normpath(args.state_dir)))
            marker = write_marker(args.marker_dir, name, verdict, args.json,
                                  args.since, metrics,
                                  prereg_path=args.prereg,
                                  markout_path=args.markout,
                                  state_path=os.path.join(
                                      args.state_dir, 'state.json'))
            print('marker', marker)
        else:
            print('marker skipped: gate is not terminal')
    return 0 if verdict == 'PASS' else 1 if verdict.startswith('FAIL:') else 0


if __name__ == '__main__':
    raise SystemExit(main())
