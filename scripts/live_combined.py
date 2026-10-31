#!/usr/bin/env python3
"""Combined q+low live desk for the registered paper profiles.

This is the real-money sibling of ``combined_shadow.py``.  It deliberately
does not carry its own strategy defaults: the quote config comes from
``combined_live_preview.TAIL5`` and the target rows come from the same
``combined_shadow.quote_combined`` call used by the paper arm.  Alongside that
it keeps the live plumbing from ``live.py``: real positions, protective
opposite-leg cancels, reconcile, merge/redeem, and the live unlock.

Dry-run is the default.  Real orders require all of:
  * --live --confirm-live
  * the existing live unlock (ALLOW_LIVE marker or POLY_ALLOW_LIVE=1)
  * data/CONCLUSION_READY.json with symmetric_ready=true (the legacy A/B
    branch is retained in the same file but is not the live-desk gate)

The executor is intentionally a separate entry point so the legacy
single-sleeve live path is not silently changed.
"""
import argparse
import json
import math
import os
import re
import signal
import sys
import threading
import time


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import combined_live_preview as preview
import combined_shadow as cs
import book_tape
import forward_h12_gate as forward_gate
import live
import live_evidence_audit
import live_fill_watch
import live_heartbeat
import live_ledger
import pmlib
import shadow


DEFAULT_STATE = 'data/live_combined_state.json'
DEFAULT_LEDGER = 'data/live_combined_state_ledger.jsonl'
DEFAULT_SEED_BYTES = 8 * 1024 * 1024
DEFAULT_MAX_LAG_BYTES = 128 * 1024 * 1024
# The recorder emits a full weather-book snapshot roughly every 140-160s and
# has observed gaps just above 300s.  Ten minutes tolerates one missed sweep;
# anything older means the live desk must stop pricing off the local tape.
try:
    MAX_BOOK_AGE_S = float(os.environ.get('PM_MAX_BOOK_AGE_S') or 600)
except ValueError:
    MAX_BOOK_AGE_S = 600.0
LEDGER_SNAPSHOT_EVERY = 10
TAIL5_CONFIG = preview.TAIL5
LIVE_PROFILE = 'cap1000_atcap3c'


class LiveStatePersistenceError(RuntimeError):
    """A live cycle cannot safely continue without durable state."""
FORWARD_ARMS = {
    'b': 'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095',
    'b200': 'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095',
    'b250': 'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095',
    'b300': 'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095',
    'b250_atcap3c': 'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095',
    'lowonly_s250_atcap3c': 'shadow_combined_lowonly_m3_s250_atcap3c_8095',
    'cap1000_atcap3c': 'shadow_combined_cap1000_q25_low20_atcap3c_8095',
    'tail5': 'shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095',
}
PAPER_STATES = {
    'b': 'data/shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095',
    'b200': 'data/shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095',
    'b250': 'data/shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095',
    'b300': 'data/shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095',
    'b250_atcap3c': 'data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095',
    'lowonly_s250_atcap3c': 'data/shadow_combined_lowonly_m3_s250_atcap3c_8095',
    'cap1000_atcap3c': 'data/shadow_combined_cap1000_q25_low20_atcap3c_8095',
    'tail5': 'data/shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095',
}


class ContextLoader:
    """Incremental books/universe loader with a bounded cold-start read.

    ``live.load_ctx`` rereads the entire books tape.  That file is currently
    >1 GiB, so doing it every 30 seconds is both slow and needless.  The paper
    desk already keeps an offset and the last book per condition; this mirrors
    that for live while falling back to the tail of the file only on a cold
    start or after a long interruption.
    """

    def __init__(self, seed_bytes=DEFAULT_SEED_BYTES,
                 max_lag_bytes=DEFAULT_MAX_LAG_BYTES):
        self.seed_bytes = int(seed_bytes)
        self.max_lag_bytes = int(max_lag_bytes)

    def load(self, st):
        path = shadow.BOOKS_FILE
        empty_path = getattr(shadow, 'EMPTY_BOOKS_FILE', '') or ''
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        try:
            empty_size = os.path.getsize(empty_path) if empty_path else 0
        except OSError:
            empty_size = 0
        off = int(st.get('book_off') or 0)
        if (off <= 0 or off > size
                or size - off > self.max_lag_bytes):
            off = max(0, size - self.seed_bytes)
        empty_off = int(st.get('empty_book_off') or 0)
        if (empty_off <= 0 or empty_off > empty_size
                or empty_size - empty_off > self.max_lag_bytes):
            empty_off = max(0, empty_size - self.seed_bytes)
        # A byte-bounded cold seed (or an offset written by an old loader) can
        # land in the middle of a JSONL row.  Never feed that partial row to the
        # strict parser; start at the next complete line instead.
        aligned = align_jsonl_offset(path, off)
        if aligned != off:
            print(f'WARNING: {path} book_off {off} was mid-line; '
                  f'aligned to {aligned}', flush=True)
            off = aligned
        empty_aligned = (align_jsonl_offset(empty_path, empty_off)
                         if empty_path else empty_off)
        if empty_aligned != empty_off:
            print(f'WARNING: {empty_path} empty_book_off {empty_off} was '
                  f'mid-line; aligned to {empty_aligned}', flush=True)
            empty_off = empty_aligned
        rows, new_off = shadow.tail_jsonl(path, off)
        empty_rows, new_empty_off = (shadow.tail_jsonl(empty_path, empty_off)
                                     if empty_path else ([], empty_off))
        keep = float(live.CFG.get('book_keep') or 300)
        validated = dict(st)
        validated['_books_last'] = {
            cond: dict(book)
            for cond, book in (st.get('_books_last') or {}).items()
        }
        books = shadow.latest_books(rows + empty_rows, validated, keep)
        tape_latest_ts = max(
            (float(b.get('ts') or 0.0) for b in books.values()), default=0.0)

        uni, tok, vol, tick = shadow.load_universe()
        if live.HIGHEST_ONLY:
            tok, vol, tick = shadow.highest_only_filter(uni, tok, vol, tick)
        pys = shadow.load_pyes()[0] if shadow.GATE else {}
        # Commit only after every parse/validation step succeeds.  Advancing the
        # byte offset before book validation would permanently skip corrupt rows.
        st['book_off'] = new_off
        st['empty_book_off'] = new_empty_off
        st['_books_last'] = validated['_books_last']
        st['_tape_latest_ts'] = tape_latest_ts
        st['_tape_books'] = len(books)
        return books, tok, vol, tick, pys


def align_jsonl_offset(path, off, max_scan=1024 * 1024):
    """Return ``off`` if it is a row boundary, else the next row boundary."""
    off = max(0, int(off or 0))
    if off == 0 or not os.path.exists(path):
        return off
    with open(path, 'rb') as fh:
        fh.seek(off - 1)
        if fh.read(1) == b'\n':
            return off
        fh.seek(off)
        data = fh.read(max_scan)
    nl = data.find(b'\n')
    if nl < 0:
        raise ValueError(f'{path}: no line boundary within {max_scan} bytes '
                         f'of offset {off}')
    return off + nl + 1


def configure_profile(cfg=None):
    """Apply the paper arm's exact q+low configuration to the live process."""
    cfg = preview.configure_tail5(cfg or TAIL5_CONFIG)
    live.HIGHEST_ONLY = True
    live.CFG['min_size'] = 5
    live.CFG['max_exposure'] = float(cfg['exposure'])
    live.CFG['book_keep'] = float(cfg['book_keep'])
    shadow.GATE = True
    return cfg


def configure_tail5(cfg=None):
    """Backward-compatible alias for the default tail5 profile."""
    return configure_profile(cfg or TAIL5_CONFIG)


def conclusion_ready(path='data/CONCLUSION_READY.json'):
    try:
        payload = pmlib.load_json_strict(path)
    except Exception as exc:
        return False, f'cannot read {path}: {type(exc).__name__}'
    if payload.get('ready') is not True:
        return False, (payload.get('reason')
                       or payload.get('symmetric_reason')
                       or 'CONCLUSION_READY is false')
    # The symmetric scope is still required; a legacy file without the split
    # must not silently authorize the live desk.
    if 'symmetric_ready' not in payload:
        return False, ('CONCLUSION_READY has no symmetric_ready field; '
                       'rerun finalize_watch/batch_summary')
    if payload.get('symmetric_ready') is not True:
        return False, (payload.get('symmetric_reason')
                       or 'symmetric deployment is not ready')
    return True, ''


GATE_HEADER_RE = re.compile(
    r'CARRY GATE\s+min_age=([0-9.]+)h\s+min_unit=([0-9.]+)c\s+'
    r'min_fills=(\d+)\s+min_buy=\$([0-9,]+).*?'
    r'settle_cov>=([0-9.]+)%\s+settle_lag=([0-9.]+)h.*?\bsince=(\S+)')


def _verified_pass_marker(marker_path, arm, stage, first_quote, gate_dir):
    """Validate a terminal marker against its immutable report and thresholds."""
    try:
        with open(marker_path, encoding='utf-8') as fh:
            lines = [line.strip() for line in fh]
    except OSError:
        return False, 'marker cannot be read'
    if len(lines) < 4 or lines[0] != 'PASS':
        return False, 'marker has no verified metadata'
    report_path = lines[1]
    if lines[2] != first_quote:
        return False, 'marker first-quote does not match the official start'
    try:
        meta = json.loads(lines[3])
    except (TypeError, ValueError):
        return False, 'marker metadata is invalid JSON'
    if not isinstance(meta, dict):
        return False, 'marker metadata is not an object'
    if (meta.get('arm') != arm or meta.get('stage') != stage
            or meta.get('verdict') != 'PASS'
            or meta.get('first_quote') != first_quote):
        return False, 'marker metadata identity does not match'
    if meta.get('report_path') != report_path:
        return False, 'marker report path does not match metadata'
    report_real = os.path.realpath(os.path.abspath(report_path))
    gate_real = os.path.realpath(os.path.abspath(gate_dir))
    if os.path.commonpath([report_real, gate_real]) != gate_real:
        return False, 'marker report is outside the gate directory'
    actual_hash = forward_gate.sha256_file(report_real)
    if not actual_hash or meta.get('report_sha256') != actual_hash:
        return False, 'marker report hash does not match'
    try:
        with open(report_real, encoding='utf-8') as fh:
            report = fh.read()
    except OSError:
        return False, 'marker report cannot be read'
    canonical_row, row_error = forward_gate.parse_canonical_gate_row(report, arm)
    if canonical_row is None:
        return False, f'canonical report row rejected: {row_error}'
    if canonical_row.get('verdict') != 'PASS':
        return False, 'canonical report row does not own a PASS verdict'
    if any(str(token).startswith('FAIL:')
           for token in canonical_row.get('verdict_tokens', [])[1:]):
        return False, 'canonical report row contains a failing verdict'
    header = GATE_HEADER_RE.search(report)
    if not header:
        return False, 'report has no threshold header'
    try:
        min_age = float(header.group(1))
        min_unit = float(header.group(2))
        min_fills = int(header.group(3))
        min_buy = float(header.group(4).replace(',', ''))
        header_cov = float(header.group(5)) / 100.0
        settle_lag = float(header.group(6))
    except (TypeError, ValueError):
        return False, 'report threshold header is malformed'
    expected_unit = max(3.83, float(forward_gate.unit_c_for(arm)))
    expected_lag = float(forward_gate.settle_lag_hours_for(arm))
    expected_cap = forward_gate.cap_for(arm)
    if expected_cap is None:
        return False, 'report arm has no explicit capital cap'
    if min_age < 120.0 or min_unit + 1e-9 < expected_unit:
        return False, 'report age/unit threshold is below the production gate'
    if min_fills < 200 or min_buy < 2000:
        return False, 'report fills/buy threshold is below the production gate'
    if header_cov + 1e-9 < 0.95:
        return False, 'report settlement-coverage threshold is below production'
    if abs(settle_lag - expected_lag) > 1e-9:
        return False, 'report settlement-lag threshold does not match the registered gate'
    if header.group(7) != first_quote:
        return False, 'report since does not match the official start'
    try:
        marker_unit = float(meta.get('unit_c'))
        marker_age = float(meta.get('min_age'))
        marker_fills = int(meta.get('min_fills'))
        marker_buy = float(meta.get('min_buy'))
        marker_cov = float(meta.get('min_cov'))
        marker_maxdd = float(meta.get('maxdd_frac'))
        marker_lag = float(meta.get('settle_lag_hours'))
        marker_cap_value = meta.get('cap')
        marker_cap = None if marker_cap_value is None else float(marker_cap_value)
    except (TypeError, ValueError):
        return False, 'marker threshold metadata is malformed'
    if (marker_age + 1e-9 < 120.0
            or marker_unit + 1e-9 < expected_unit
            or marker_fills < 200 or marker_buy < 2000
            or marker_cov + 1e-9 < 0.95
            or not 0.0 < marker_maxdd <= 0.25):
        return False, 'marker threshold metadata is below the production gate'
    if abs(marker_lag - expected_lag) > 1e-9:
        return False, 'marker settlement-lag metadata does not match the gate'
    if expected_cap is not None and (
            marker_cap is None or abs(marker_cap - expected_cap) > 1e-9):
        return False, 'marker capital-cap metadata does not match the production profile'
    metric_failures = forward_gate.gate_metric_failures(
        canonical_row, arm,
        min_age=max(120.0, min_age, marker_age),
        min_unit_c=max(expected_unit, min_unit, marker_unit),
        min_fills=max(200, min_fills, marker_fills),
        min_buy=max(2000.0, min_buy, marker_buy),
        min_cov=max(0.95, header_cov, marker_cov),
        maxdd_frac=marker_maxdd,
        cap=expected_cap)
    if metric_failures:
        return False, 'report metrics fail the frozen gate: ' + ', '.join(
            metric_failures)
    return True, ''


def paper_config_status(profile, state_dir=None):
    """Check the running paper arm's persisted config fingerprint.

    Quote-plan parity is not enough: the historical B evidence uses a 2x FIFO
    queue stress, so a paper process at the old 1x default is a different fill
    model even when its visible quotes match.  The paper desk writes
    ``state.json.config`` on startup; a missing fingerprint is therefore an
    unknown configuration and must fail closed.
    """
    frozen = dict(preview.profile_defaults(profile))
    state_dir = state_dir or PAPER_STATES.get(profile)
    if not state_dir:
        return False, f'no registered paper state for profile {profile!r}'
    path = os.path.join(state_dir, 'state.json')
    try:
        state = pmlib.load_json_strict(path)
    except (OSError, ValueError) as exc:
        return False, f'cannot read paper state {path}: {type(exc).__name__}'
    cfg = state.get('config') if isinstance(state, dict) else None
    if not isinstance(cfg, dict):
        return False, 'paper state has no config fingerprint; restart required'
    for key, want in frozen.items():
        if key == 'profile':
            continue
        # An unpinned queue multiplier is the historical 1x profile.  The
        # remaining parameters must still match exactly.
        if key == 'queue_mult' and want is None:
            continue
        got = cfg.get(key)
        try:
            if isinstance(want, bool):
                same = got is want
            elif isinstance(want, (int, float)):
                same = abs(float(got) - float(want)) <= 1e-9
            elif want is None:
                # state_config_snapshot flattens nullable optional sleeve
                # fields to 0.0.  The nested v2 snapshot below is authoritative,
                # so accept that representation here instead of falsely
                # rejecting a frozen profile with an unset q tail/premium.
                same = got is None or (
                    not isinstance(got, bool)
                    and isinstance(got, (int, float))
                    and abs(float(got)) <= 1e-9)
            else:
                same = str(got) == str(want)
        except (TypeError, ValueError):
            same = False
        if not same:
            return False, f'paper {key}={got!r} != frozen {want!r}'
    # New paper states persist the complete sleeve config.  The version marker
    # is mandatory: without it, a legacy flat fingerprint could omit nested
    # research flags (pair-at-cap, continuation, hedge limits, etc.).
    raw_version = cfg.get('config_version')
    if raw_version is None:
        return False, 'paper config_version is missing; restart required'
    try:
        version = int(raw_version)
    except (TypeError, ValueError):
        return False, f"invalid paper config_version={raw_version!r}"
    if version != 2:
        return False, f"unsupported paper config_version={raw_version!r}"
    for sleeve, current in (('q', cs.Q_CFG), ('low', cs.LOW_CFG),
                            ('yes', cs.YES_CFG),
                            ('combined', cs.COMBINED_CFG)):
        got = cfg.get(sleeve)
        want = cs._canonical_cfg(current)
        if got != want:
            return False, f'paper {sleeve} sleeve config differs from live profile'
    for key, want in (
            ('weather_gate', bool(shadow.GATE)),
            ('books_file', str(shadow.BOOKS_FILE)),
            ('prints_files', list(shadow.PRINTS_FILES))):
        if cfg.get(key) != want:
            return False, f'paper {key} differs from live data source'
    # The live loop cadence and redemption rotation are part of the fill /
    # settlement model, not cosmetic runtime knobs.  A v2 state proves
    # these fields exist; legacy states cannot, so the explicit live gate
    # still requires the matching CLI cadence below.
    for key, want in (('cycle', 30), ('settle_fetch_cycles', 40)):
        got = cfg.get(key)
        try:
            same = int(got) == int(want)
        except (TypeError, ValueError):
            same = False
        if not same:
            return False, f'paper {key}={got!r} != frozen {want!r}'
    heartbeat = os.path.join(state_dir, 'heartbeat.txt')
    try:
        age = time.time() - os.path.getmtime(heartbeat)
    except OSError:
        return False, f'paper heartbeat missing: {heartbeat}'
    if age > 300:
        return False, f'paper heartbeat stale ({age:.0f}s > 300s)'
    if frozen.get('queue_mult') is None:
        return True, 'profile has no queue_mult pin; other config matches'
    return True, ''


def live_forward_gate_status(profile, profile_explicit,
                             start_file='data/forward_h12/start.json',
                             gate_dir='data/forward_h12/gate'):
    if not profile_explicit:
        return False, 'real trading requires an explicit --profile'
    if str(profile) != LIVE_PROFILE:
        return False, (f'profile {profile!r} is not the authorized live profile '
                       f'{LIVE_PROFILE!r}')
    arm = FORWARD_ARMS.get(profile)
    if not arm:
        return False, f'profile {profile!r} has no registered forward gate'
    try:
        starts = pmlib.load_json_strict(start_file).get('arms') or {}
    except (OSError, ValueError) as exc:
        return False, f'cannot read official forward starts: {type(exc).__name__}'
    info = starts.get(arm) or {}
    if not info.get('first_nonzero_quotes_utc'):
        return False, f'{arm} has no official first-quote timestamp'
    if info.get('state_dir') != f'data/{arm}':
        return False, f'{arm} official state directory does not match'

    stage = '120h'
    base = os.path.join(gate_dir, f'{arm}_{stage}')
    done_path, fail_path = base + '.done', base + '.fail'
    done_exists, fail_exists = os.path.exists(done_path), os.path.exists(fail_path)
    if done_exists and fail_exists:
        return False, f'{stage} has conflicting PASS/FAIL markers'
    if fail_exists:
        return False, f'{stage} gate failed'
    if not done_exists:
        return False, f'{stage} gate has not passed'

    # A 30d failure is terminal even when the 120h marker exists.  This is a
    # blocker, not a diagnostic; the live desk must not start after it.
    long_fail = os.path.join(gate_dir, f'{arm}_30d.fail')
    if os.path.exists(long_fail):
        return False, '30d gate failed'

    # The marker/report pair is a local audit artifact.  It can be generated
    # by the public writer for arbitrary text, so it is never sufficient for a
    # live unlock.  Recompute the verdict from the canonical paper state/event
    # tape under fixed production thresholds, then use the marker only as an
    # integrity-checked consistency artifact below.
    canonical_ok, canonical_reason, _metrics = (
        forward_gate.canonical_gate_status(
            arm, info['first_nonzero_quotes_utc'], info['state_dir']))
    if not canonical_ok:
        return False, f'{stage} canonical gate rejected: {canonical_reason}'

    ok, reason = _verified_pass_marker(
        done_path, arm, stage, info['first_nonzero_quotes_utc'], gate_dir)
    if not ok:
        return False, f'{stage} marker rejected: {reason}'
    return True, ''


def live_profile_config_status(profile, cfg):
    try:
        frozen = dict(preview.profile_defaults(profile))
    except KeyError:
        return False, f'profile {profile!r} has no frozen configuration'
    if dict(cfg) != frozen:
        return False, 'live parameters differ from the frozen profile'
    return True, ''


def live_profile_allowlist_status(profile):
    """The only production live profile is the registered cap1000 arm."""
    if str(profile) != LIVE_PROFILE:
        return False, (f'profile {profile!r} is not the authorized live profile '
                       f'{LIVE_PROFILE!r}')
    return True, ''


def _load_existing_live_state(path, profile):
    """Load canonical state without creating or renaming it."""
    if not os.path.isfile(path) or os.path.getsize(path) <= 0:
        raise ValueError('canonical live state is missing or empty')
    state = pmlib.load_json_strict(path)
    live._validate_live_state(state)
    if not isinstance(state.get('profile'), str) or not state['profile'].strip():
        raise ValueError('live state has no profile identity')
    if state['profile'] != profile:
        raise ValueError(
            f'live state profile {state["profile"]!r} != {profile!r}')
    if 'last_trade_ts' not in state:
        raise ValueError('live state has no last_trade_ts')
    for field in ('tok_pairs', '_books_last', 'quoted_tokens'):
        if field not in state:
            raise ValueError(f'live state has no {field}')
    return state


def _existing_live_identity_status(state_path, ledger_path, profile,
                                   strict_tail=True):
    """Validate pre-existing state/ledger identity without opening the SDK."""
    try:
        _load_existing_live_state(state_path, profile)
    except Exception as exc:
        return False, f'canonical live state rejected: {type(exc).__name__}: {exc}'
    if not os.path.isfile(ledger_path) or os.path.getsize(ledger_path) <= 0:
        return False, 'canonical live ledger is missing or empty'
    try:
        if strict_tail:
            live_evidence_audit.load_ledger_events(ledger_path)
        ledger = live_ledger.LiveLedger(
            ledger_path, wallet=None, profile=profile, repair=False)
        events = ledger.events()
    except Exception as exc:
        return False, f'canonical live ledger rejected: {type(exc).__name__}: {exc}'
    if not events:
        return False, 'canonical live ledger has no events'
    wallets = {str(event.get('wallet') or '').strip().lower()
               for event in events}
    if len(wallets) != 1 or '' in wallets:
        return False, 'canonical live ledger wallet identity is missing or inconsistent'
    return True, ''


def live_p4_evidence_status(state_path, ledger_path,
                            profile=LIVE_PROFILE):
    """Strict local-evidence gate required before production live startup."""
    profile_ok, profile_reason = live_profile_allowlist_status(profile)
    if not profile_ok:
        return False, profile_reason
    identity_ok, identity_reason = _existing_live_identity_status(
        state_path, ledger_path, profile, strict_tail=True)
    if not identity_ok:
        return False, f'BLOCKED / NOT READY: {identity_reason}'
    try:
        result = live_evidence_audit.audit_live_evidence(
            state_path, ledger_path)
    except Exception as exc:
        return False, (f'BLOCKED / INVALID EVIDENCE: P4 audit failed '
                       f'({type(exc).__name__}: {str(exc)[:160]})')
    status = str(result.get('status') or 'BLOCKED / NOT READY')
    if status == 'READY FOR SMALL LIVE SMOKE REVIEW':
        return True, ''
    details = list(result.get('errors') or ())
    details.extend(result.get('evidence_gaps') or ())
    reason = status
    if details:
        reason += ': ' + '; '.join(str(item) for item in details[:4])
    return False, reason


def live_runtime_config_status(interval, redeem_every, merge, redeem):
    """Reject live runtime switches that would diverge from the paper arm."""
    try:
        interval_ok = abs(float(interval) - 30.0) <= 1e-9
    except (TypeError, ValueError, OverflowError):
        interval_ok = False
    if not interval_ok:
        return False, 'live interval must be 30s to match paper'
    try:
        redeem_ok = int(redeem_every) == 40
    except (TypeError, ValueError, OverflowError):
        redeem_ok = False
    if not redeem_ok:
        return False, 'live redeem-every must be 40 to match paper'
    if not merge:
        return False, 'live merge must stay enabled to match paper'
    if not redeem:
        return False, 'live redeem must stay enabled to match paper settlement'
    return True, ''


def acquire_live_lock(path, write_pid=True):
    """Hold an exclusive process lock for the lifetime of the live desk."""
    import fcntl
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    # Audit callers pass write_pid=False so a read-only reconciliation never
    # truncates or rewrites an existing lock file.
    if not write_pid and os.path.exists(path):
        fh = open(path, 'rb')
    else:
        fh = open(path, 'a+')
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    if write_pid:
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()))
        fh.flush()
    return fh


def load_shadow_inventory(st, state_dir):
    """Refresh dry-run inventory from a paper state without copying its clock.

    The paper desk writes ``state.json`` atomically every cycle.  A dry-run
    must reread it before every quote plan: loading only once makes the dry
    desk keep stale positions after paper fills, merges or settlements, so the
    subsequent budget/event-cap calculations are no longer a paper mirror.

    The paper state is validated with the same fail-closed schema checks as
    the paper loader.  A parseable but structurally invalid file must abort
    the cycle; treating ``positions`` as empty would silently turn a corrupted
    ledger into a fresh portfolio.
    """
    path = os.path.join(state_dir, 'state.json')
    src = pmlib.load_json_strict(path)
    shadow._validate_state(src)
    end = src.get('_end')
    if end is not None and not isinstance(end, dict):
        raise ValueError('paper state._end is not an object')
    books_last = src.get('_books_last')
    if books_last is not None and not isinstance(books_last, dict):
        raise ValueError('paper state._books_last is not an object')
    mid_hist = src.get('_mid_hist')
    if mid_hist is not None and not isinstance(mid_hist, dict):
        raise ValueError('paper state._mid_hist is not an object')
    st['_dry_positions'] = src['positions']
    st['_end'] = shadow.merge_ends(st.get('_end'), src.get('_end'))
    if mid_hist is not None:
        st['_mid_hist'] = mid_hist
    if books_last:
        merged = dict(st.get('_books_last') or {})
        merged.update(books_last)
        st['_books_last'] = merged
    return src


def load_paper_mid_history(st, state_dir):
    """Copy only paper's 3h NO-mid history into a live startup state.

    The quote planner's stable-3h gate is stateful.  A live process that starts
    from a fresh prewarm can quote differently from the paper arm that has been
    running continuously.  The history is market data, not inventory, so it is
    safe to inherit it while leaving every paper position/order untouched.
    """
    path = os.path.join(state_dir, 'state.json')
    src = pmlib.load_json_strict(path)
    shadow._validate_state(src)
    mid_hist = src.get('_mid_hist')
    if mid_hist is not None and not isinstance(mid_hist, dict):
        raise ValueError('paper state._mid_hist is not an object')
    if mid_hist is not None:
        # An empty dict is meaningful: paper has no stable-3h evidence yet, so
        # live must not silently replace it with a different prewarm history.
        st['_mid_hist'] = dict(mid_hist)
    return src


def _managed_tokens(st, tok=None, ledger=None, intents=None, persist=True):
    """Strategy-owned tokens only; never every token in the universe."""
    managed = live.managed_tokens_from_state(st, ledger=ledger)
    managed |= {str(intent['token']) for intent in (intents or [])
                if intent.get('token')}

    pair_map = dict(st.get('tok_pairs') or {})
    for cond, pair in (tok or {}).items():
        if cond == '_end' or not pair:
            continue
        a, b = str(pair[0]), str(pair[1])
        if a in managed or b in managed:
            managed.update((a, b))
            pair_map.setdefault(a, b)
            pair_map.setdefault(b, a)

    if persist:
        st['quoted_tokens'] = list(dict.fromkeys(managed))[-4000:]
        st['tok_pairs'] = {k: v for k, v in pair_map.items()
                           if k in managed or v in managed}
        st['tok_pairs'] = dict(list(st['tok_pairs'].items())[-4000:])
    return managed


def tape_freshness(st, now=None):
    """Whether the local book tape is fresh enough to price real orders."""
    latest = st.get('_tape_latest_ts')
    if latest is None:
        return dict(known=False, fresh=True, age_s=None, latest_ts=None,
                    books=st.get('_tape_books'))
    try:
        latest = float(latest)
    except (TypeError, ValueError, OverflowError):
        latest = 0.0
    now = time.time() if now is None else float(now)
    try:
        keep = float(live.CFG.get('book_keep') or 300.0)
    except (TypeError, ValueError, OverflowError):
        keep = 0.0
    # A freshness claim cannot exceed the cache's retention window: an old row
    # is discarded before it could be used to price an order.
    max_age = min(float(MAX_BOOK_AGE_S), keep)
    if not math.isfinite(max_age) or max_age <= 0:
        max_age = 0.0
    age = (max(0.0, now - latest) if latest > 0 else None)
    fresh = (latest > 0 and latest <= now + 300
             and age is not None and age <= max_age)
    return dict(known=True, fresh=fresh, age_s=age, latest_ts=latest,
                books=st.get('_tape_books'), max_age_s=max_age)


def _record_live_snapshot(client, ledger, st, phase, tokens):
    """Record a post-event wallet snapshot without making it a hard failure."""
    if ledger is None:
        return
    try:
        prior = ledger.latest('position_snapshot')
        rows = live.fetch_positions(
            client, user=live._funder(client), tokens=tokens)
        guard = live.position_snapshot_guard(
            prior, rows, tokens=tokens, ledger=ledger)
        if guard:
            ledger.append('position_snapshot_guard', guard,
                          cycle=st['cycle'])
            print('  snapshot guard:', guard.get('reason'), flush=True)
            return
        _raw, collateral_usd = live.fetch_collateral(client)
        ledger.record_position_snapshot(
            rows, cycle=st['cycle'], phase=phase,
            collateral_usd=collateral_usd)
    except Exception as exc:
        try:
            ledger.append('snapshot_error',
                          dict(phase=phase,
                               error=f'{type(exc).__name__}: {exc}'),
                          cycle=st['cycle'])
        except Exception:
            pass


def _intent_target_notional(intent):
    try:
        price = float(intent['price'])
        size = float(intent['size'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if (not math.isfinite(price) or not math.isfinite(size)
            or price < 0.0 or price > 1.0 or size < 0.0):
        return None
    return price * size


def _intent_reserved_cash(intent, open_orders, preserve_partial, quote_meta):
    """Cash the reconcile pass will reserve for one target intent.

    An unchanged sticky partial keeps only its residual shares.  A new or
    replaced target reserves its full target notional; stale managed orders
    are cancelled first and therefore do not count.  ``None`` means the row
    cannot be valued safely and must fail closed.
    """
    target = _intent_target_notional(intent)
    if target is None:
        return None
    if not preserve_partial:
        return target
    key = live._order_key(intent)
    matches = [o for o in (open_orders or ())
               if live._is_buy_order(o) and live._order_key(o) == key]
    if len(matches) != 1:
        return target
    order = matches[0]
    try:
        desired = float(intent['size'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    meta = (quote_meta or {}).get(live._meta_key(key))
    meta_ok = False
    if meta is not None:
        try:
            meta_ok = (abs(float(meta.get('size', -1)) - desired) <= 1e-9
                       and live._sleeve_key(meta.get('sleeve_sizes')) ==
                       live._sleeve_key(intent.get('sleeve_sizes')))
        except (TypeError, ValueError):
            meta_ok = False
    if (not meta_ok
            or abs(live._original_size(order) - desired) > 1e-9):
        return target
    remaining = live._remaining_strict(order)
    if remaining is None:
        return None
    if remaining <= 1e-9:
        # reconcile cannot preserve a fully consumed order; it will cancel and
        # re-place the full target.
        return target
    try:
        price = float(intent['price'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(price) or price < 0.0 or price > 1.0:
        return None
    return remaining * price


def plan_cash_capped_intents(intents, cash_usd, *, open_orders=None,
                             managed=None, preserve_partial=False,
                             quote_meta=None):
    """Cap planner intents against collateral minus resting BUY reservations.

    ``collateral_usd`` is the CLOB wallet balance.  The exchange treats open
    BUY orders as reserved: available = balance - sum(remaining * price).
    Managed orders that are absent from the target set will be cancelled by
    ``live.reconcile`` and therefore free their reservation; orders outside
    ``managed`` stay resting and must be deducted here.
    """
    intents = list(intents or ())
    result = dict(kept=[], target_notional=0.0, reserved=0.0,
                  unmanaged_reserved=0.0, available=0.0,
                  dropped=len(intents), resting_buy_usd=None,
                  ok=True, reason=None)
    if cash_usd is None:
        result.update(ok=False, reason='cash_unknown')
        return result
    try:
        cash = max(0.0, float(cash_usd))
    except (TypeError, ValueError, OverflowError):
        result.update(ok=False, reason='cash_invalid')
        return result
    if not math.isfinite(cash):
        result.update(ok=False, reason='cash_invalid')
        return result
    if open_orders is None:
        # Legacy callers have no resting snapshot.  Preserve the old
        # target-notional cap rather than pretending reservations are zero.
        kept, used = [], 0.0
        for intent in intents:
            cost = _intent_target_notional(intent)
            if cost is not None and used + cost <= cash + 1e-9:
                kept.append(intent)
                used += cost
        result.update(kept=kept, target_notional=used, reserved=used,
                      available=cash, dropped=len(intents) - len(kept),
                      reason='no_open_order_snapshot')
        return result

    open_orders = list(open_orders)
    resting_total = live.resting_buy_collateral(open_orders)
    if resting_total is None:
        result.update(ok=False, reason='resting_buy_invalid')
        return result
    managed_set = (None if managed is None
                   else {str(token) for token in managed if token})
    if managed_set is None:
        unmanaged = []
    else:
        unmanaged = [order for order in open_orders
                     if live._is_buy_order(order)
                     and str(live._g(order, 'asset_id', 'token_id',
                                     default='')) not in managed_set]
    unmanaged_reserved = live.resting_buy_collateral(unmanaged)
    if unmanaged_reserved is None:
        result.update(ok=False, reason='unmanaged_resting_buy_invalid')
        return result
    available = max(0.0, cash - unmanaged_reserved)
    kept, target_notional, reserved = [], 0.0, 0.0
    invalid = False
    for intent in intents:
        cost = _intent_reserved_cash(
            intent, open_orders, preserve_partial, quote_meta)
        if cost is None:
            invalid = True
            continue
        if reserved + cost <= available + 1e-9:
            kept.append(intent)
            target_notional += _intent_target_notional(intent) or 0.0
            reserved += cost
    result.update(
        kept=kept, target_notional=target_notional, reserved=reserved,
        unmanaged_reserved=unmanaged_reserved, available=available,
        dropped=len(intents) - len(kept), resting_buy_usd=resting_total,
        ok=not invalid,
        reason=('intent_cash_invalid' if invalid else None))
    return result


def cap_intents_by_cash(intents, cash_usd, **kwargs):
    """Backward-compatible wrapper around ``plan_cash_capped_intents``."""
    plan = plan_cash_capped_intents(intents, cash_usd, **kwargs)
    return plan['kept'], plan['target_notional'], plan['dropped']


def run_cycle(client, live_mode, st, ctx=None, loader=None, cfg=None,
              do_merge=True, do_redeem=True, redeem_every=40,
              dry_state_dir=None, ledger=None, placement_allowed=True,
              fill_signals=None, fill_signal_source=None,
              runtime_gate=None):
    cfg = cfg or configure_tail5()
    st['cycle'] = int(st.get('cycle') or 0) + 1
    pending_block = False
    pending_reason = None
    runtime_unlock_ok = True
    runtime_unlock_reason = None

    def check_runtime_unlock():
        nonlocal runtime_unlock_ok, runtime_unlock_reason
        if not live_mode or runtime_gate is None:
            runtime_unlock_ok = True
            return True
        try:
            runtime_unlock_ok = bool(runtime_gate())
        except Exception as exc:
            runtime_unlock_ok = False
            runtime_unlock_reason = (f'live unlock check failed: '
                                     f'{type(exc).__name__}: {exc}')
        else:
            runtime_unlock_reason = (None if runtime_unlock_ok
                                     else 'live unlock was revoked')
        return runtime_unlock_ok
    merge_pending = {str(cond).lower()
                     for cond in (st.get('_merge_reflection_pending') or [])
                     if cond}
    accounting_block = bool(st.get('_settlement_read_failed', False))
    cooldown = int(st.pop('_pending_recovery_cooldown', 0) or 0)
    pending_read_failed = False
    try:
        pending_before = (live_ledger.pending_transactions(ledger)
                          if ledger is not None else [])
    except Exception as exc:
        pending_before = []
        pending_read_failed = True
        print('  pending transaction state read failed:',
              type(exc).__name__, str(exc)[:120], flush=True)
    pending = list(pending_before)
    if pending_read_failed:
        pending_block = True
        pending_reason = 'pending transaction state is unknown'
    if pending_before and live_mode:
        try:
            live.reconcile_pending_transactions(
                client, ledger, cycle=st['cycle'])
        except Exception as exc:
            # Recovery evidence is best-effort here.  Never let a ledger write
            # failure skip the fill-protection pass below; keep the pending
            # block and let the next cycle retry.
            print('  pending transaction recovery failed:',
                  type(exc).__name__, str(exc)[:120], flush=True)
        try:
            pending = live_ledger.pending_transactions(ledger)
        except Exception as exc:
            pending = list(pending_before)
            print('  pending transaction re-read failed:',
                  type(exc).__name__, str(exc)[:120], flush=True)
        if not pending:
            st['_pending_recovery_cooldown'] = 1
    if pending_before or pending:
        pending_block = True
        pending_reason = 'pending merge/redeem confirmation'
        print(f'  placement skipped: {len(pending)} pending merge/redeem '
              f'transaction(s) are not confirmed (recovered this cycle: '
              f'{len(pending_before) - len(pending)})', flush=True)
        if ledger is not None:
            try:
                ledger.append('pending_transaction_guard',
                              dict(pending=pending,
                                   recovered=len(pending_before) - len(pending)),
                              cycle=st['cycle'])
            except Exception as exc:
                print('  pending transaction guard ledger append failed:',
                      type(exc).__name__, str(exc)[:120], flush=True)
    elif cooldown > 0:
        pending_block = True
        pending_reason = 'pending transaction recovery cooldown'
        print('  placement skipped: one-cycle recovery cooldown', flush=True)
        if ledger is not None:
            try:
                ledger.append('pending_transaction_guard',
                              dict(pending=[], recovered=0, cooldown=cooldown),
                              cycle=st['cycle'])
            except Exception as exc:
                print('  cooldown guard ledger append failed:',
                      type(exc).__name__, str(exc)[:120], flush=True)
    elif accounting_block:
        pending_block = True
        pending_reason = 'previous settlement read failed'
        print('  placement skipped: previous settlement read failed', flush=True)
        if ledger is not None:
            try:
                ledger.append('settlement_read_guard', cycle=st['cycle'])
            except Exception as exc:
                print('  settlement-read guard ledger append failed:',
                      type(exc).__name__, str(exc)[:120], flush=True)

    sell_settlements = []
    if live_mode and ledger is not None:
        try:
            sell_settlements = live_ledger.open_sell_settlements(ledger)
        except Exception as exc:
            pending_block = True
            pending_reason = 'pending sell settlement state is unknown'
            print('  sell settlement state read failed:',
                  type(exc).__name__, str(exc)[:120], flush=True)
        if sell_settlements:
            pending_block = True
            pending_reason = 'pending sell settlement'
            print(f'  placement skipped: {len(sell_settlements)} accepted '
                  'sell settlement(s) are not confirmed', flush=True)
            try:
                ledger.append('pending_sell_settlement_guard',
                              dict(pending=sell_settlements),
                              cycle=st['cycle'])
            except Exception as exc:
                print('  pending sell settlement guard append failed:',
                      type(exc).__name__, str(exc)[:120], flush=True)

    ledger_signals = []
    if live_mode and ledger is not None:
        try:
            ledger_signals = live_ledger.open_fill_signal_guards(ledger)
        except Exception as exc:
            pending_block = True
            pending_reason = 'fill-signal guard state is unknown'
            print('  fill-signal guard read failed:',
                  type(exc).__name__, str(exc)[:120], flush=True)

    source_signals, source_known = _drain_fill_signal_source(fill_signal_source)
    if not source_known:
        pending_block = True
        pending_reason = 'fill-signal source unavailable'
    signals = _merge_fill_signals(
        st.get('_unconfirmed_fill_signals'),
        _merge_fill_signals(ledger_signals,
                            _merge_fill_signals(fill_signals, source_signals)))
    if live_mode:
        signals = _scope_fill_signals(signals, st, ledger)
    signal_protected = True
    if signals:
        if live_mode and not pending_block:
            pending_block = True
            pending_reason = 'unconfirmed fill event'
        print(f'  fill signal guard: {len(signals)} event(s) await REST '
              'confirmation; placement blocked', flush=True)
        signal_protected, guard_ledger_ok = _protect_signal_set(
            client, st, signals, ledger, st['cycle'])
        if not signal_protected:
            pending_block = True
            pending_reason = 'fill-signal protection not confirmed'
        elif not guard_ledger_ok:
            pending_block = True
            pending_reason = 'fill-signal guard ledger write failed'

    cursor_before = float(st.get('last_trade_ts') or 0.0)

    def absorb_late_signals(batch=None):
        """Drain signals that arrived after the initial cycle snapshot."""
        nonlocal signals, signal_protected, pending_block, pending_reason
        incoming, source_known = _drain_fill_signal_source(fill_signal_source)
        if not source_known:
            pending_block = True
            pending_reason = 'fill-signal source unavailable'
        signals = _merge_fill_signals(signals, incoming)
        active = _merge_fill_signals(
            st.get('_unconfirmed_fill_signals'), incoming)
        if live_mode:
            active = _scope_fill_signals(active, st, ledger)
        if active:
            st['_unconfirmed_fill_signals'] = active
            if not pending_block:
                pending_block = True
                pending_reason = 'unconfirmed fill event'
            if incoming:
                protected, guard_ok = _protect_signal_set(
                    client, st, active, ledger, st['cycle'])
                signal_protected = signal_protected and protected
                if not protected:
                    pending_block = True
                    pending_reason = 'fill-signal protection not confirmed'
                elif not guard_ok:
                    pending_block = True
                    pending_reason = 'fill-signal guard ledger write failed'
            remaining = (_remaining_fill_signals(active, batch)
                         if batch is not None else active)
            if remaining:
                st['_unconfirmed_fill_signals'] = remaining
                _hold_fill_cursor_for_signals(st, remaining, cursor_before)
            else:
                st.pop('_unconfirmed_fill_signals', None)
                _clear_fill_signal_guard(ledger, st['cycle'], active)
        elif batch is not None:
            st.pop('_unconfirmed_fill_signals', None)
            _clear_fill_signal_guard(ledger, st['cycle'], signals)

    batch = None
    prior_snapshot = None
    if live_mode:
        if ledger is not None:
            # Capture the baseline before process_fill_batch appends new fill
            # evidence and before the current-cycle snapshot is recorded.
            prior_snapshot = ledger.latest('position_snapshot')
        # Run fill detection/protection before loading the large book tape.
        # A websocket wake-up then reaches the protective cancel immediately,
        # instead of waiting for the incremental context load.  The state pair
        # map is sufficient here; the universe map is refreshed below.
        batch = live.process_fill_batch(
            client, st, tok={}, ledger=ledger, cycle=st['cycle'],
            pair_cap=1.0 - float(cs.COMBINED_CFG.get('min_edge', 0.02)),
            commit=False)
        protected = batch['protected']
        if not protected and not pending_block:
            # A failed protective cancel is a state-changing safety failure,
            # not just a reason to skip new quotes.  Do not merge/redeem while
            # an unsafe opposite order may still be resting.
            pending_block = True
            pending_reason = 'protective cancel not confirmed'
            print('  placement skipped: protective cancel not confirmed',
                  flush=True)
            if ledger is not None:
                ledger.append(
                    'protective_cancel_guard',
                    dict(reason=pending_reason), cycle=st['cycle'])
        if batch.get('pending'):
            if not pending_block:
                pending_block = True
                pending_reason = 'pending account trade finality'
                print('  placement skipped: account trade is not CONFIRMED',
                      flush=True)
            if ledger is not None:
                ledger.append(
                    'pending_trade_guard',
                    dict(pending=len(batch['pending']),
                         trade_keys=[list(live._trade_key(trade))
                                     for trade in batch['pending']]),
                    cycle=st['cycle'])
        remaining_signals = _remaining_fill_signals(signals, batch)
        if remaining_signals:
            st['_unconfirmed_fill_signals'] = remaining_signals
            _hold_fill_cursor_for_signals(st, remaining_signals, cursor_before)
            if not pending_block:
                pending_block = True
                pending_reason = 'unconfirmed fill event'
        else:
            st.pop('_unconfirmed_fill_signals', None)
            _clear_fill_signal_guard(ledger, st['cycle'], signals)

    if live_mode and ledger is not None:
        ambiguous_ok, _ambiguous_remaining = live.resolve_ambiguous_order_guards(
            client, ledger, cycle=st['cycle'], state=st)
        if not ambiguous_ok:
            if not pending_block:
                pending_block = True
                pending_reason = 'ambiguous order cleanup not confirmed'
            print('  placement skipped: ambiguous order cleanup not confirmed',
                  flush=True)

    if not live_mode and dry_state_dir:
        # Refresh before inventory is consumed.  The source is the paper
        # desk's atomic state file, not a startup-only snapshot.
        load_shadow_inventory(st, dry_state_dir)
    ctx = ctx or (loader.load(st) if loader is not None else live.load_ctx())
    books, tok, vol, tick, pys = ctx
    if books:
        last = dict(st.get('_books_last') or {})
        last.update(books)
        st['_books_last'] = last
    tape = tape_freshness(st)
    tape_fresh = (not tape['known']) or tape['fresh']
    if live_mode and not tape_fresh:
        age = ('never observed' if tape['age_s'] is None
               else f'{tape["age_s"]:.0f}s old')
        print(f'  placement skipped: market tape is stale ({age})',
              flush=True)
        stale_scope = live.managed_tokens_from_state(st, tok=tok,
                                                     ledger=ledger)
        try:
            n, confirmed = live.cancel_open_orders_for_tokens(
                client, stale_scope, ledger=ledger, cycle=st['cycle'],
                reason='stale_market_tape', state=st)
        except Exception as exc:
            n, confirmed = 0, False
            print('  stale-tape cancel raised:',
                  type(exc).__name__, str(exc)[:120], flush=True)
        if not confirmed and not pending_block:
            pending_block = True
            pending_reason = 'stale-tape cancellation not confirmed'
        if ledger is not None:
            ledger.append(
                'tape_stale_guard',
                dict(age_s=tape['age_s'], latest_ts=tape['latest_ts'],
                     books=tape['books'], cancelled=n, confirmed=confirmed),
                cycle=st['cycle'])

    open_orders = None
    prior_snapshot = None
    if live_mode:
        scope = _managed_tokens(st, tok=tok, ledger=ledger)
        if ledger is not None:
            record_snapshot = (st['cycle'] == 1
                               or st['cycle'] % LEDGER_SNAPSHOT_EVERY == 0)
            if batch and (batch.get('fills') or batch.get('pending')):
                # Never persist a possibly stale wallet view as the baseline
                # that a later fill-reflection check will trust.
                record_snapshot = False
            prior_snapshot = ledger.latest('position_snapshot')
            snapshot = live.collect_account_snapshot(
                client, ledger=ledger, cycle=st['cycle'], phase='start',
                record=False)
            position_rows = snapshot['positions']
            collateral_usd = snapshot.get('collateral_usd')
            open_orders = list(snapshot.get('open_orders') or ())
            try:
                snapshot_guard = live.position_snapshot_guard(
                    prior_snapshot, position_rows, tokens=scope, ledger=ledger)
            except Exception as exc:
                snapshot_guard = dict(
                    reason='position listing could not be validated',
                    error=f'{type(exc).__name__}: {exc}')
            if snapshot_guard:
                if not pending_block:
                    pending_block = True
                    pending_reason = snapshot_guard['reason']
                    print('  placement skipped:', pending_reason, flush=True)
                if ledger is not None:
                    ledger.append('position_snapshot_guard', snapshot_guard,
                                  cycle=st['cycle'])
                record_snapshot = False
            elif record_snapshot and ledger is not None:
                ledger.record_position_snapshot(
                    position_rows, cycle=st['cycle'], phase='start',
                    collateral_usd=collateral_usd,
                    open_orders=open_orders)
        else:
            position_rows = live.fetch_positions(
                client, user=live._funder(client))
            try:
                _raw, collateral_usd = live.fetch_collateral(client)
            except Exception:
                collateral_usd = None
            if client is not None and hasattr(client, 'list_open_orders'):
                try:
                    open_orders = live.sdk_items_complete(client.list_open_orders())
                except Exception:
                    open_orders = None
            else:
                open_orders = []
        inv = live.inventory_from_positions(position_rows, tokens=scope)
        if live_mode and ledger is not None and not pending_block:
            try:
                durable_orders = live_ledger.unresolved_order_state(ledger)
            except Exception as exc:
                durable_orders = None
                pending_block = True
                pending_reason = 'durable order state is unknown'
                print('  placement skipped: durable order state is unknown',
                      type(exc).__name__, str(exc)[:120], flush=True)
            if durable_orders is not None:
                visible_order_ids = set()
                for row in open_orders or ():
                    if isinstance(row, dict):
                        order_id = row.get('id') or row.get('order_id') or ''
                    else:
                        order_id = (getattr(row, 'id', None)
                                    or getattr(row, 'order_id', None) or '')
                    if order_id:
                        visible_order_ids.add(str(order_id))
                missing_accepted = [
                    str(item.get('order_id')) for item in
                    (durable_orders.get('accepted') or ())
                    if str(item.get('order_id') or '') not in visible_order_ids]
                if durable_orders.get('inflight') or missing_accepted:
                    pending_block = True
                    pending_reason = ('order submission or accepted order is '
                                      'not yet reconcilable')
                    print('  placement skipped:', pending_reason, flush=True)
                    if ledger is not None:
                        ledger.append(
                            'order_lifecycle_guard',
                            dict(inflight=len(durable_orders.get('inflight') or ()),
                                 missing_accepted=missing_accepted),
                            cycle=st['cycle'])
        if merge_pending:
            still = [cond for cond in sorted(merge_pending)
                     if cond in inv
                     and min(float(inv[cond].get('yes') or 0.0),
                             float(inv[cond].get('no') or 0.0)) > 1e-9]
            if still:
                if not pending_block:
                    pending_block = True
                    pending_reason = 'previous merge not reflected in wallet positions'
                    print('  placement skipped: previous merge is not yet '
                          'visible in wallet positions', flush=True)
                if ledger is not None:
                    ledger.append('merge_reflection_guard',
                                  dict(conditions=still), cycle=st['cycle'])
            else:
                st.pop('_merge_reflection_pending', None)
        if (ledger is not None and batch and batch.get('fills')
                and not pending_block):
            reflected, mismatches = live.fills_reflected_in_positions(
                ledger, batch['fills'], position_rows, snapshot=prior_snapshot)
            if not reflected:
                pending_block = True
                pending_reason = 'confirmed fill not reflected in wallet positions'
                print('  placement skipped: confirmed fill is not yet visible '
                      'in wallet positions', flush=True)
                ledger.append('fill_reflection_guard',
                              dict(mismatches=mismatches[:20]),
                              cycle=st['cycle'])
            else:
                # Only now is it safe to advance the fill cursor.  If the
                # wallet position view was still stale, the next cycle will
                # re-detect the same fill (ledger booking is idempotent) and
                # retry the protective/reflection check instead of quoting
                # from an inventory that does not include it.
                live.commit_fill_cursor(st)
                if record_snapshot is False:
                    ledger.record_position_snapshot(
                        position_rows, cycle=st['cycle'], phase='post_fill',
                        collateral_usd=collateral_usd,
                        open_orders=snapshot.get('open_orders'))
    else:
        inv = st.get('_dry_positions') or {}
        collateral_usd = None

    merge_ran = False
    if live_mode and not check_runtime_unlock() and not pending_block:
        pending_block = True
        pending_reason = runtime_unlock_reason
        print('  placement skipped:', pending_reason, flush=True)
    if do_merge and not pending_block:
        merge_ran = True
        if live_mode:
            # Cancel pre-merge quotes before the on-chain merge.  The merge
            # transaction can take seconds; leaving completion orders resting
            # during that window can create an unplanned naked leg after the
            # inventory they were hedging has already been burned.
            merged = live.merge_complete_sets(
                client, inv, cancel_first=True,
                ledger=ledger, cycle=st['cycle'], tokens=scope, state=st)
            if merged:
                rows = live.fetch_positions(
                    client, user=live._funder(client), tokens=scope)
                post_inv = live.inventory_from_positions(rows, tokens=scope)
                stale = []
                for cond, pos in inv.items():
                    before_yes = float(pos.get('yes') or 0.0)
                    before_no = float(pos.get('no') or 0.0)
                    after = post_inv.get(cond) or {}
                    after_yes = float(after.get('yes') or 0.0)
                    after_no = float(after.get('no') or 0.0)
                    if min(before_yes, before_no) > 1e-9:
                        # A merged pair must disappear; a residual one-sided
                        # leg is fine.  Both legs still present means stale.
                        if min(after_yes, after_no) > 1e-9:
                            stale.append(cond)
                    elif (after_yes + 1e-9 < before_yes
                          or after_no + 1e-9 < before_no):
                        # A one-sided position cannot vanish because of a merge.
                        stale.append(cond)
                _raw_balance, collateral_usd = live.fetch_collateral(client)
                if stale:
                    st['_merge_reflection_pending'] = sorted(stale)
                    if not pending_block:
                        pending_block = True
                        pending_reason = 'merge not reflected in wallet positions'
                        print('  placement skipped: merge is not yet visible in '
                              'wallet positions', flush=True)
                    if ledger is not None:
                        ledger.append('merge_reflection_guard',
                                      dict(conditions=sorted(stale)),
                                      cycle=st['cycle'])
                elif ledger is not None:
                    ledger.record_position_snapshot(
                        rows, cycle=st['cycle'], phase='post_merge',
                        collateral_usd=collateral_usd)
                inv = post_inv
        else:
            live.print_merge_plan(inv)
    if live_mode and ledger is not None:
        failed_merge = sorted({
            str((event.get('data') or {}).get('condition_id'))
            for event in ledger.events('merge_failed')
            if event.get('cycle') == st['cycle']
            and (event.get('data') or {}).get('condition_id')})
        if failed_merge:
            if not pending_block:
                pending_block = True
                pending_reason = 'merge failed; inventory is uncertain'
                print('  placement skipped: merge failed this cycle', flush=True)
            ledger.append('merge_failure_guard',
                          dict(conditions=failed_merge), cycle=st['cycle'])
        precancel_failed = [
            event for event in ledger.events('merge_precancel_failed')
            if event.get('cycle') == st['cycle']]
        if precancel_failed:
            if not pending_block:
                pending_block = True
                pending_reason = 'pre-merge cancellation not confirmed'
                print('  placement skipped: pre-merge cancellation was not '
                      'confirmed', flush=True)
            ledger.append(
                'merge_precancel_guard',
                dict(events=len(precancel_failed)), cycle=st['cycle'])

    # A merge/redeem wait can block this loop for several seconds (the SDK
    # environment caps it, but it is still non-zero).  Re-run the authoritative
    # fill pass after the merge and before the next placement, so a trade that
    # arrived while the chain transaction was pending cannot leave an unsafe
    # opposite quote resting through the next reconciliation window.
    late_batch = None
    if live_mode and merge_ran and not pending_block:
        try:
            late_batch = live.process_fill_batch(
                client, st, tok=tok, ledger=ledger, cycle=st['cycle'],
                pair_cap=1.0 - float(cs.COMBINED_CFG.get('min_edge', 0.02)),
                positions=inv, commit=False)
        except Exception as exc:
            pending_block = True
            pending_reason = 'post-merge fill detection failed'
            print('  placement skipped: post-merge fill detection failed:',
                  type(exc).__name__, str(exc)[:120], flush=True)
            if ledger is not None:
                ledger.append(
                    'post_merge_fill_guard',
                    dict(error=f'{type(exc).__name__}: {exc}'),
                    cycle=st['cycle'])
        else:
            if not late_batch.get('protected'):
                pending_block = True
                pending_reason = 'post-merge protective cancel not confirmed'
            if late_batch.get('pending'):
                pending_block = True
                pending_reason = 'post-merge fill is not CONFIRMED'
                if ledger is not None:
                    ledger.append(
                        'post_merge_fill_guard',
                        dict(pending=len(late_batch['pending']),
                             trade_keys=[list(live._trade_key(trade))
                                         for trade in late_batch['pending']]),
                        cycle=st['cycle'])
            late_fills = list(late_batch.get('fills') or ())
            if late_fills and not pending_block:
                rows = live.fetch_positions(
                    client, user=live._funder(client), tokens=scope)
                reflected, mismatches = live.fills_reflected_in_positions(
                    ledger, late_fills, rows, snapshot=prior_snapshot)
                if not reflected:
                    pending_block = True
                    pending_reason = ('post-merge fill not reflected in '
                                      'wallet positions')
                    print('  placement skipped: post-merge fill is not yet '
                          'visible in wallet positions', flush=True)
                    if ledger is not None:
                        ledger.append(
                            'post_merge_fill_guard',
                            dict(mismatches=mismatches[:20]),
                            cycle=st['cycle'])
                else:
                    live.commit_fill_cursor(st)
                    inv = live.inventory_from_positions(rows, tokens=scope)
                    _raw_balance, collateral_usd = live.fetch_collateral(client)
                    if ledger is not None:
                        ledger.record_position_snapshot(
                            rows, cycle=st['cycle'], phase='post_late_fill',
                            collateral_usd=collateral_usd)

    if live_mode and merge_ran:
        absorb_late_signals(late_batch)

    if live_mode and not pending_block:
        # Use one authoritative order snapshot for both the cash reservation
        # calculation and reconcile.  A merge/protective cancel may have
        # removed orders since the start-of-cycle snapshot; stale reservations
        # must not silently reduce (or inflate) the target budget.
        if client is not None and hasattr(client, 'list_open_orders'):
            try:
                open_orders = live.sdk_items_complete(client.list_open_orders())
            except Exception as exc:
                open_orders = None
                pending_block = True
                pending_reason = 'open-order state is unknown'
                print('  placement skipped: open-order state is unknown',
                      flush=True)
                if ledger is not None:
                    ledger.append(
                        'open_order_guard',
                        dict(error=f'{type(exc).__name__}: {exc}'),
                        cycle=st['cycle'])
        elif open_orders is None:
            open_orders = []

    now = time.time()
    shadow.update_mid_hist(st, books, now)
    qstate = preview.prepare_state(st, inv, tok, books)
    out = preview.build_intents(books, tok, vol, tick, pys, qstate, cfg)
    managed = _managed_tokens(st, tok, ledger=ledger, intents=out['kept'],
                              persist=False)
    cash_trimmed = 0
    cash_guard_ok = None
    cash_plan = None
    if live_mode:
        quote_meta = st.setdefault('quote_meta', {})
        if open_orders is None:
            cash_plan = dict(
                kept=[], target_notional=0.0, reserved=0.0,
                unmanaged_reserved=0.0, available=0.0,
                dropped=len(out['kept']), resting_buy_usd=None,
                ok=False, reason='open_orders_unknown')
        else:
            cash_plan = plan_cash_capped_intents(
                out['kept'], collateral_usd, open_orders=open_orders,
                managed=managed, preserve_partial=True,
                quote_meta=quote_meta)
        out['kept'] = cash_plan['kept']
        out['kept_notional'] = cash_plan['target_notional']
        cash_trimmed = cash_plan['dropped']
        cash_reserved = (cash_plan['reserved']
                         + cash_plan['unmanaged_reserved'])
        cash_guard_ok = (collateral_usd is not None
                         and open_orders is not None
                         and cash_plan['ok']
                         and cash_reserved <= float(collateral_usd) + 1e-9
                         and cash_trimmed == 0)
        if cash_trimmed or collateral_usd is None:
            print('  pUSD cash guard:',
                  'UNKNOWN balance -> no new quotes' if collateral_usd is None
                  else f'${collateral_usd:.2f} available, '
                       f'${out["kept_notional"]:.2f} kept, '
                       f'{cash_trimmed} intent(s) dropped', flush=True)
        if ledger is not None:
            ledger.append(
                'collateral_guard',
                dict(collateral_usd=collateral_usd,
                     planner_kept=len(out['kept']) + cash_trimmed,
                     kept=len(out['kept']), kept_notional=out['kept_notional'],
                     cash_reserved=cash_reserved,
                     resting_buy_usd=cash_plan['resting_buy_usd'],
                     unmanaged_resting_usd=cash_plan['unmanaged_reserved'],
                     available_for_target=cash_plan['available'],
                     dropped=cash_trimmed, ok=cash_guard_ok,
                     reason=cash_plan['reason'],
                     note='merge/redeem proceeds settle in pUSD; balance is re-read next cycle'),
                cycle=st['cycle'])

    sample = ''
    if not live_mode and out['kept']:
        first = out['kept'][0]
        sample = (f"  sample {first['cond'][:10]}… {first['leg']:<3} "
                  f"px {first['price']:.3f} sz {first['size']:g}")
    print(f"[{time.strftime('%H:%M:%S')}] cycle {st['cycle']} "
          f"rows {len(out['rows'])} intents {len(out['intents'])} "
          f"kept {len(out['kept'])} event-adj {len(out['trimmed'])} "
          f"(drop {out['event_dropped']}/resize {out['event_resized']}) "
          f"inv ${out['inventory_cost']:.0f} budget ${out['budget']:.0f} "
          f"resting ${out['kept_notional']:.0f} "
          f"event-max ${out['max_event_usage']:.0f}{sample}", flush=True)
    if ledger is not None:
        ledger.append(
            'quote_plan',
            dict(rows=len(out['rows']), intents=len(out['intents']),
                 kept=len(out['kept']), inventory_cost=out['inventory_cost'],
                 budget=out['budget'], kept_notional=out['kept_notional'],
                 event_cap=out['event_cap'],
                 max_event_usage=out['max_event_usage'],
                 off_grid=len(out['off_grid']),
                 undersized=len(out['undersized'])),
            cycle=st['cycle'])

    if live_mode:
        # The merge wait and quote planning can both take seconds.  Re-drain
        # immediately before reconciliation so a websocket signal cannot slip
        # between the last REST pass and a new BUY.
        absorb_late_signals(None)

    allow_now = (placement_allowed() if callable(placement_allowed)
                 else placement_allowed)
    runtime_unlock_ok = check_runtime_unlock()
    cash_unknown = (live_mode and (collateral_usd is None
                                   or open_orders is None
                                   or (cash_plan is not None
                                       and not cash_plan['ok'])))
    if live_mode and (not protected or not signal_protected or not allow_now
                      or not runtime_unlock_ok
                      or not tape_fresh or pending_block or cash_unknown):
        if pending_block:
            reason = pending_reason
        elif not protected:
            reason = 'protective cancel not confirmed'
        elif not signal_protected:
            reason = 'fill-signal protection not confirmed'
        elif not allow_now:
            reason = 'order heartbeat is stale'
        elif not runtime_unlock_ok:
            reason = runtime_unlock_reason or 'live unlock was revoked'
        elif not tape_fresh:
            reason = 'market tape is stale'
        elif collateral_usd is None:
            reason = 'pUSD balance is unknown'
        elif open_orders is None:
            reason = 'open-order state is unknown'
        else:
            reason = (f'cash guard rejected: '
                      f'{cash_plan.get("reason") if cash_plan else "unknown"}')
        print(f'  placement skipped: {reason}', flush=True)
        placed = 0
        if ledger is not None:
            ledger.append('placement_skipped',
                          dict(reason=reason),
                          cycle=st['cycle'])
    else:
        if live_mode:
            # Close the final race between the pre-check and the actual
            # reconcile call.  A newly drained signal must suppress the call.
            absorb_late_signals(None)
        if live_mode and pending_block:
            reason = pending_reason or 'unconfirmed fill event'
            print(f'  placement skipped: {reason}', flush=True)
            placed = 0
            if ledger is not None:
                ledger.append('placement_skipped',
                              dict(reason=reason),
                              cycle=st['cycle'])
        else:
            # Only a reachable placement path may adopt the planned tokens into
            # this desk's durable managed scope.  Cancelled/blocked planning
            # cycles must not claim tokens they never attempted to own.
            managed = _managed_tokens(
                st, tok, ledger=ledger, intents=out['kept'], persist=True)
            kwargs = dict(managed=managed, preserve_partial=True,
                          quote_meta=st.setdefault('quote_meta', {}),
                          open_orders=open_orders, state=st)
            if ledger is not None:
                kwargs.update(ledger=ledger, cycle=st['cycle'])
            placed = live.reconcile(client, out['kept'], live_mode, **kwargs)
    # Paper books final settlements every cycle.  Redeem is rate-limited below
    # because it sends an on-chain transaction, but the accounting read must
    # not wait 40 cycles or live P&L/inventory would diverge from paper.
    settlement_groups = None
    settlement_added = False
    if live_mode and ledger is not None:
        settlement_before = len(ledger.events('settlement'))
        try:
            settlement_groups = live.record_live_settlements(
                client, ledger, cycle=st['cycle'], tokens=managed)
            st.pop('_settlement_read_failed', None)
        except Exception as exc:
            st['_settlement_read_failed'] = f'{type(exc).__name__}: {exc}'
            raise
        settlement_added = len(ledger.events('settlement')) > settlement_before
    if settlement_added:
        _record_live_snapshot(client, ledger, st, 'post_settle', managed)
    # Paper settles AFTER its quote cycle; redeeming before the quote plan
    # makes the live desk pause on a slow on-chain transaction and use a
    # different inventory snapshot.  Keep the same order here: quote/reconcile
    # first, redeem last, and let the next cycle see the updated inventory.
    if live_mode and not check_runtime_unlock() and not pending_block:
        pending_block = True
        pending_reason = runtime_unlock_reason
        print('  placement skipped:', pending_reason, flush=True)
    if do_redeem and not pending_block:
        if live_mode:
            # Paper credits a final settlement immediately.  Live cannot spend
            # pUSD until redeem, so retry every cycle while any resolved
            # position is still visible.  ``redeem_resolved`` skips conditions
            # whose latest settlement is already covered by a confirmed redeem,
            # so this retries failures without re-sending successful calls.
            # The periodic rotation remains a fallback for a resolved position
            # that the managed-token settlement read missed.
            if settlement_groups:
                redeemed = live.redeem_resolved(
                    client, dry=False, ledger=ledger, cycle=st['cycle'],
                    tokens=managed, groups=settlement_groups,
                    cancel_first=(client is not None), state=st)
                if redeemed:
                    _record_live_snapshot(client, ledger, st,
                                          'post_redeem', managed)
            elif (st['cycle'] == 1
                  or st['cycle'] % max(1, int(redeem_every)) == 0):
                redeemed = live.redeem_resolved(
                    client, dry=False, ledger=ledger, cycle=st['cycle'],
                    tokens=managed, cancel_first=(client is not None), state=st)
                if redeemed:
                    _record_live_snapshot(client, ledger, st,
                                          'post_redeem', managed)
        else:
            live.redeem_resolved(client, dry=True)
    if live_mode:
        # Redeem runs last, but a fill during that wait must still be persisted
        # and protected before the cycle returns; the next cycle must start
        # blocked on the unresolved signal.
        absorb_late_signals(None)
    out.update(live_mode=live_mode, placed=placed, cycle=st['cycle'],
               fill_signals=len(signals),
               fill_signals_remaining=len(st.get('_unconfirmed_fill_signals') or []),
               pending_block=pending_block)
    out.update(collateral_usd=collateral_usd, cash_guard_ok=cash_guard_ok,
               cash_trimmed=cash_trimmed,
               tape_fresh=tape_fresh, tape_age_s=tape.get('age_s'),
               tape_latest_ts=tape.get('latest_ts'),
               cash_reserved=(None if cash_plan is None
                              else cash_plan['reserved']
                              + cash_plan['unmanaged_reserved']),
               resting_buy_usd=(None if cash_plan is None
                                else cash_plan['resting_buy_usd']),
               available_for_target=(None if cash_plan is None
                                     else cash_plan['available']))
    if ledger is not None:
        ledger.append('cycle_completed',
                      dict(placed=placed, kept=len(out['kept'])),
                      cycle=st['cycle'])
    return out


def summary(out):
    keys = ('cycle', 'live_mode', 'inventory_cost', 'budget', 'budget_ok',
            'rows_notional', 'kept_notional', 'event_cap',
            'max_event_usage', 'event_cap_ok', 'rows', 'intents', 'kept',
            'event_dropped', 'event_resized', 'off_grid', 'undersized',
            'price_snapped',
            'duplicate_merges', 'placed', 'collateral_usd', 'cash_guard_ok',
            'cash_trimmed', 'cash_reserved', 'resting_buy_usd',
            'available_for_target', 'pending_block', 'fill_signals',
            'fill_signals_remaining', 'tape_fresh', 'tape_age_s',
            'tape_latest_ts')
    result = {k: out.get(k) for k in keys}
    result['rows'] = len(out['rows'])
    result['intents'] = len(out['intents'])
    result['kept'] = len(out['kept'])
    result['event_adjusted'] = len(out['trimmed'])
    result['off_grid'] = len(out['off_grid'])
    result['undersized'] = len(out['undersized'])
    result['budget'] = round(float(result['budget']), 2)
    result['rows_notional'] = round(float(result['rows_notional']), 2)
    result['kept_notional'] = round(float(result['kept_notional']), 2)
    result['inventory_cost'] = round(float(result['inventory_cost']), 2)
    result['max_event_usage'] = round(float(result['max_event_usage']), 2)
    if result.get('collateral_usd') is not None:
        result['collateral_usd'] = round(float(result['collateral_usd']), 2)
    if result.get('tape_age_s') is not None:
        result['tape_age_s'] = round(float(result['tape_age_s']), 1)
    for key in ('cash_reserved', 'resting_buy_usd', 'available_for_target'):
        if result.get(key) is not None:
            result[key] = round(float(result[key]), 2)
    return result


def show_config(cfg, loader):
    st = dict(positions={}, _end={}, _books_last={})
    prewarm = cs.load_prewarm(st)
    paper_state = PAPER_STATES.get(cfg.get('profile'))
    if paper_state and os.path.isdir(paper_state):
        try:
            load_paper_mid_history(st, paper_state)
        except Exception as exc:
            print(f'WARNING: cannot seed show-config mid history from '
                  f'{paper_state}: {type(exc).__name__}: {exc}', flush=True)
    books, tok, vol, tick, pys = loader.load(st)
    shadow.update_mid_hist(st, books, time.time())
    st['_end'] = shadow.merge_ends(st.get('_end'), tok.get('_end'))
    qstate = preview.prepare_state(st, {}, tok, books)
    out = preview.build_intents(books, tok, vol, tick, pys, qstate, cfg)
    result = dict(
        profile=cfg.get('profile', 'tail5'),
        config=cfg,
        q=dict(size=cs.Q_CFG['size'], fav=cs.Q_CFG['fav_size'],
               fav_min=cs.Q_CFG['fav_size_min'],
               premium=cs.Q_CFG['premium_size'],
               premium_min=cs.Q_CFG['premium_size_min'],
               tail=cs.Q_CFG['tail_size'],
               tail_min=cs.Q_CFG['tail_size_min'],
               leg=[cs.Q_CFG['min_leg_price'], cs.Q_CFG['max_leg_price']],
               hours=[cs.Q_CFG['min_hours_to_end'],
                      cs.Q_CFG['max_hours_to_end']],
               improve=cs.Q_CFG.get('improve')),
        low=dict(size=cs.LOW_CFG['size'],
                 leg=[cs.LOW_CFG['min_leg_price'],
                      cs.LOW_CFG['max_leg_price']],
                 hours=[cs.LOW_CFG['min_hours_to_end'],
                        cs.LOW_CFG['max_hours_to_end']],
                 min_edge=cs.LOW_CFG['min_edge'],
                 improve=cs.LOW_CFG.get('improve'),
                 pair_at_cap=cs.LOW_CFG.get('pair_complete_at_cap', False),
                 pair_min_edge=cs.LOW_CFG.get('pair_complete_min_edge')),
        priority=list(cs.SLEEVE_ORDER),
        prewarm_conditions=prewarm,
        mid_hist_conditions=len(st.get('_mid_hist') or {}),
        universe_conditions=len(tok),
        books=len(books),
        rows=len(out['rows']), intents=len(out['intents']),
        kept=len(out['kept']), event_trimmed=len(out['trimmed']),
        event_dropped=out['event_dropped'],
        event_resized=out['event_resized'],
        off_grid=len(out['off_grid']), undersized=len(out['undersized']),
        price_snapped=out['price_snapped'],
        duplicate_merges=out['duplicate_merges'],
        rows_notional=round(out['rows_notional'], 2),
        kept_notional=round(out['kept_notional'], 2),
        max_event_usage=round(out['max_event_usage'], 2),
        budget_ok=out['budget_ok'], event_cap_ok=out['event_cap_ok'])
    print(json.dumps(result, indent=1, default=str))
    return result


def build_parser(defaults=None):
    defaults = defaults or preview.TAIL5
    ap = argparse.ArgumentParser()
    ap.add_argument('--show-config', action='store_true',
                    help='print the effective profile config and quote plan; no orders')
    ap.add_argument('--check-live-gates', action='store_true',
                    help='read-only check of explicit profile, forward gates, and conclusion readiness')
    ap.add_argument('--preflight', action='store_true',
                    help='read-only wallet/approval/collateral preflight (requires PRIVATE_KEY)')
    ap.add_argument('--loop', action='store_true')
    ap.add_argument('--minutes', type=float, default=1440)
    ap.add_argument('--interval', type=float, default=30)
    ap.add_argument('--live', action='store_true')
    ap.add_argument('--confirm-live', action='store_true')
    ap.add_argument('--emergency-flatten-confirm', action='store_true',
                    help='explicitly authorize the isolated emergency flatten path')
    ap.add_argument('--state-path', default=DEFAULT_STATE)
    ap.add_argument('--ledger-path', default=None,
                    help='append-only live JSONL ledger (default: derived from --state-path)')
    ap.add_argument('--audit-live', action='store_true',
                    help='read-only reconciliation of ledger vs wallet trades, positions, orders, activity')
    ap.add_argument('--flatten', action='store_true',
                    help='exit the managed/weather positions; with --live --confirm-live, cancel then SELL')
    ap.add_argument('--flatten-all', action='store_true',
                    help='flatten every OPEN wallet position (requires --live for orders)')
    ap.add_argument('--flatten-condition', action='append', default=[],
                    metavar='CONDITION_ID',
                    help='limit flatten/audit exit to a condition; repeatable')
    ap.add_argument('--flatten-slippage', type=float, default=0.02,
                    help='SELL min-price floor = best bid - this (default 0.02)')
    ap.add_argument('--flatten-min-price', type=float, default=None,
                    help='absolute SELL min-price floor (default: bid-slippage only)')
    ap.add_argument('--flatten-order-type', choices=('FAK', 'FOK'),
                    default='FAK')
    ap.add_argument('--flatten-wait-seconds', type=float, default=60.0)
    ap.add_argument('--shadow-state', default=None,
                    help='dry-run inventory source: a combined shadow state directory')
    ap.add_argument('--no-shadow-state', action='store_true',
                    help='dry-run with empty inventory instead of the profile paper state')
    ap.add_argument('--merge', dest='merge', action='store_true', default=True,
                    help='merge complete sets at cycle start (default on; matches paper)')
    ap.add_argument('--no-merge', dest='merge', action='store_false')
    ap.add_argument('--redeem', dest='redeem', action='store_true', default=True,
                    help='redeem resolved positions (default on; matches paper settlement)')
    ap.add_argument('--no-redeem', dest='redeem', action='store_false')
    ap.add_argument('--redeem-every', type=int, default=40,
                    help='redeem listing interval in cycles (default 40)')
    ap.add_argument('--no-fill-ws', action='store_true',
                    help='disable the authenticated user-event wake-up; '
                         'keep the account-trades polling fallback')
    ap.add_argument('--no-prewarm', action='store_true',
                    help='do not load data/state/prewarm_mid_hist.json')
    ap.add_argument('--seed-mb', type=float,
                    default=DEFAULT_SEED_BYTES / (1024.0 * 1024.0),
                    help='cold-start book tape tail (MiB, default 8)')
    ap.add_argument('--json-out', default=None)
    ap.add_argument('--profile', choices=sorted(preview.PROFILES),
                    default=defaults.get('profile', 'tail5'))
    preview.add_config_args(ap, defaults=defaults)
    return ap


def _write_json(path, payload):
    if not path:
        return
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, 'w') as fh:
        json.dump(payload, fh, indent=1, default=str)


def default_ledger_path(state_path):
    if state_path.endswith('.json'):
        return state_path[:-5] + '_ledger.jsonl'
    return state_path + '.ledger.jsonl'


def _start_order_heartbeat(ledger, st, credentials=None):
    """Start the API-key-wide cancel-on-timeout heartbeat."""
    def heartbeat_event(kind, **data):
        if kind == 'heartbeat_ok':
            return
        try:
            ledger.append(kind, data, cycle=st.get('cycle'))
        except Exception as exc:
            print('heartbeat ledger event failed:', type(exc).__name__,
                  str(exc)[:120], flush=True)

    heartbeat = live_heartbeat.OrderHeartbeatMonitor(
        lambda: live.build_client(True, credentials=credentials),
        on_event=heartbeat_event)
    try:
        try:
            heartbeat.start()
        except Exception as exc:
            print('REFUSED: live order heartbeat unavailable ->',
                  type(exc).__name__, str(exc)[:160])
            raise SystemExit(2)
        ledger.append('heartbeat_started',
                      dict(heartbeat_id=heartbeat.heartbeat_id,
                           interval_s=heartbeat.interval_s,
                           max_age_s=heartbeat.max_age_s),
                      cycle=st.get('cycle'))
    except BaseException:
        try:
            heartbeat.stop()
        except Exception as exc:
            print('heartbeat cleanup after startup failure failed:',
                  type(exc).__name__, str(exc)[:120], flush=True)
        raise
    return heartbeat


def _start_heartbeat_or_cancel(client, ledger, st):
    """Start the API-key-wide heartbeat; if unavailable, cancel our orders."""
    try:
        return _start_order_heartbeat(
            ledger, st, credentials=getattr(client, 'credentials', None))
    except BaseException:
        try:
            n, confirmed = live.cancel_open_orders_for_tokens(
                client, live.managed_tokens_from_state(st, ledger=ledger),
                ledger=ledger, cycle=st.get('cycle'),
                reason='heartbeat_start_failed', state=st)
            print(f'heartbeat startup cleanup: cancelled={n} '
                  f'confirmed={confirmed}', flush=True)
        except Exception as exc:
            print('heartbeat startup cleanup failed:',
                  type(exc).__name__, str(exc)[:140], flush=True)
        raise


def _wait_for_fill_or_stop(stop_event, watcher, timeout):
    """Wait for a fill wake-up or shutdown, with a short stop poll."""
    deadline = time.monotonic() + max(0.0, float(timeout))
    while not stop_event.is_set():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        if watcher is None:
            stop_event.wait(remaining)
            return False
        if watcher.wait(min(0.5, remaining)):
            watcher.consume()
            return True
    return False


def _startup_cancel_managed(client, ledger, st, reason='startup_failed'):
    """Best-effort cancel of this desk's orders after a startup failure."""
    try:
        scope = live.managed_tokens_from_state(st, ledger=ledger)
        n_cancelled, confirmed = live.cancel_open_orders_for_tokens(
            client, scope, ledger=ledger, cycle=st.get('cycle'), reason=reason,
            state=st)
        print(f'startup cleanup ({reason}): cancelled={n_cancelled} '
              f'confirmed={confirmed}', flush=True)
        return confirmed
    except Exception as exc:
        print(f'startup cleanup ({reason}) failed:',
              type(exc).__name__, str(exc)[:160], flush=True)
        return False


def _merge_fill_signals(existing, incoming):
    """Deduplicate websocket protection signals across cycles."""
    out = []
    seen = set()
    for signal in list(existing or []) + list(incoming or []):
        if not isinstance(signal, dict):
            continue
        key = (signal.get('kind'), signal.get('signal_id'),
               signal.get('asset_id'), signal.get('side'),
               round(float(signal.get('size') or 0.0), 8),
               signal.get('status'))
        if key in seen:
            continue
        seen.add(key)
        out.append(dict(signal))
    return out[-128:]


def _drain_fill_signal_source(source):
    """Drain a live signal source, returning ``(signals, known)``."""
    if source is None:
        return [], True
    try:
        return list(source() or []), True
    except Exception as exc:
        print('  fill-signal source failed:', type(exc).__name__,
              str(exc)[:120], flush=True)
        return [], False


def _scope_fill_signals(signals, st, ledger):
    if not signals:
        return []
    scope = live.managed_tokens_from_state(st, ledger=ledger)
    return [signal for signal in signals
            if str(signal.get('asset_id') or '') in scope]


def _clear_fill_signal_guard(ledger, cycle, signals):
    """Durably clear fill signals after REST proves they are covered."""
    if ledger is None or not signals:
        return True
    try:
        keys = tuple(key for key in
                     (live_ledger.fill_signal_key(signal)
                      for signal in signals) if key)
        ledger.append(
            'fill_signal_guard_cleared', dict(signals=list(signals)),
            cycle=cycle, key=('fill_signal_guard_cleared', keys, cycle))
        return True
    except Exception as exc:
        print('  fill-signal clear ledger append failed:',
              type(exc).__name__, str(exc)[:120], flush=True)
        return False


def _protect_signal_set(client, st, signals, ledger, cycle):
    """Persist and protect a merged signal set.

    Returns ``(protected, guard_ledger_ok)``.  The caller decides whether the
    signal set remains unresolved after the current REST pass.
    """
    if not signals:
        return True, True
    st['_unconfirmed_fill_signals'] = signals
    guard_ledger_ok = True
    if ledger is not None:
        try:
            ledger.append(
                'fill_signal_guard', dict(signals=signals), cycle=cycle,
                key=('fill_signal_guard', tuple(
                    (s.get('kind'), s.get('signal_id'), s.get('asset_id'),
                     s.get('side'), round(float(s.get('size') or 0), 8))
                for s in signals), cycle))
        except Exception as exc:
            guard_ledger_ok = False
            print('  fill-signal guard ledger append failed:',
                  type(exc).__name__, str(exc)[:120], flush=True)
    protected = _protect_fill_signals(
        client, st, signals, ledger=ledger, cycle=cycle)
    return protected, guard_ledger_ok


def _protect_fill_signals(client, st, signals, ledger=None, cycle=None):
    """Cancel opposite quotes from websocket signals before REST confirms."""
    if not signals:
        return True
    protected = True
    scope = live.managed_tokens_from_state(st, ledger=ledger)
    for signal in signals:
        side = str(signal.get('side') or '').upper()
        result = 0
        if side == 'BUY':
            try:
                result = live.cancel_opposite(
                    client, {}, signal, st.get('tok_pairs'), pair_cap=None)
            except Exception as exc:
                result = -1
                print('  fill-signal protection raised:',
                      type(exc).__name__, str(exc)[:120], flush=True)
        elif side == 'UNKNOWN':
            condition = str(signal.get('condition_id') or '')
            if not condition:
                result = -1
            else:
                try:
                    n, ok = live.cancel_orders_for_conditions(
                        client, [condition], ledger=ledger, cycle=cycle,
                        reason='fill_signal_unattributed', state=st)
                except Exception as exc:
                    n, ok = 0, False
                    print('  fill-signal unattributed protection raised:',
                          type(exc).__name__, str(exc)[:120], flush=True)
                result = 1 if ok else -1
                if ok:
                    print(f'  fill-signal unattributed: cancelled {n} order(s) '
                          f'on {condition[:12]}', flush=True)
        if result == -1 and scope:
            n, ok = live.cancel_open_orders_for_tokens(
                client, scope, ledger=ledger, cycle=cycle,
                reason='fill_signal_fallback', state=st)
            if ok:
                result = 1
                print(f'  fill-signal fallback: cancelled {n} managed order(s)',
                      flush=True)
        if result == -1:
            protected = False
        if ledger is not None:
            try:
                ledger.append(
                    'fill_signal',
                    dict(signal=signal, result=result,
                         protected=result in (0, 1)),
                    cycle=cycle,
                    key=('fill_signal', signal.get('kind'),
                         signal.get('signal_id'), signal.get('asset_id'),
                         signal.get('side'),
                         round(float(signal.get('size') or 0), 8),
                         signal.get('status'), result))
            except Exception as exc:
                # The cancel is the safety action.  A ledger write failure must
                # not turn a completed cancel into an uncaught cycle failure;
                # keep placement blocked and retry the signal next cycle.
                protected = False
                print('  fill-signal ledger append failed:',
                      type(exc).__name__, str(exc)[:120], flush=True)
    return protected


def _remaining_fill_signals(signals, batch):
    """Drop signals once REST account trades cover their cumulative size."""
    if not signals:
        return []
    totals, id_totals = {}, {}
    failed_totals, failed_id_totals = {}, {}

    def add_trade(trade, by_asset, by_id):
        asset = str(live._g(trade, 'asset_id', 'asset', 'token_id',
                            default='') or '')
        side = str(live._g(trade, 'side', default='') or '').upper()
        size = live._num(live._g(trade, 'size', default=0.0))
        trader_side = str(live._g(trade, 'trader_side', default='') or '').upper()
        if (trader_side == 'MAKER'
                and not bool(live._g(trade, '_own_fill', default=False))):
            # A raw maker row describes the taker at the top level.  Without
            # own-slice attribution, it cannot prove coverage for any of our
            # order signals, even when the asset/side happen to match.
            return
        if asset and side:
            by_asset[(asset, side)] = by_asset.get((asset, side), 0.0) + size
        trade_id = live._text_value(live._g(trade, 'id', 'trade_id',
                                            default=''))
        taker_id = live._text_value(live._g(trade, 'taker_order_id',
                                            'order_id', default=''))
        if trade_id:
            by_id[trade_id] = by_id.get(trade_id, 0.0) + size
        if taker_id:
            by_id[taker_id] = by_id.get(taker_id, 0.0) + size
        maker_orders = live._g(trade, 'maker_orders', default=()) or ()
        for maker in maker_orders:
            oid = live._text_value(live._g(maker, 'order_id', 'id',
                                           default=''))
            amount = live._num(live._g(maker, 'matched_amount', 'size',
                                       default=size))
            if oid:
                by_id[oid] = by_id.get(oid, 0.0) + amount
        if not maker_orders:
            # ``attribute_own_fill`` returns per-order matched amounts, not
            # just the aggregate own slice.  Never credit the aggregate size
            # to every order id: one trade can fill several maker orders and
            # only the per-order amount proves each signal is covered.
            amounts = live._g(trade, 'maker_order_amounts', default={}) or {}
            if isinstance(amounts, dict):
                for oid, amount in amounts.items():
                    oid = live._text_value(oid)
                    amount = live._num(amount)
                    if oid and amount > 0:
                        by_id[oid] = by_id.get(oid, 0.0) + amount

    for trade in ((batch or {}).get('fills', [])
                  + (batch or {}).get('pending', [])):
        add_trade(trade, totals, id_totals)
    # FAILED is terminal: it creates no position, but it must still cover and
    # clear a protection signal queued while the trade was only MATCHED.
    for trade in (batch or {}).get('failed', []):
        add_trade(trade, failed_totals, failed_id_totals)
    out = []
    for signal in signals:
        want = float(signal.get('size') or 0.0)
        signal_id = signal.get('signal_id')
        if signal_id and signal.get('kind') == 'trade':
            if (str(signal_id) in id_totals
                    or str(signal_id) in failed_id_totals):
                continue
            # A trade signal is tied to one exchange trade id.  Its REST row
            # is authoritative once it appears, regardless of whether the
            # maker's own slice is smaller than the taker's top-level size.
            out.append(signal)
            continue
        elif signal_id:
            have = (id_totals.get(str(signal_id), 0.0)
                    + failed_id_totals.get(str(signal_id), 0.0))
        else:
            key = (str(signal.get('asset_id') or ''),
                   str(signal.get('side') or '').upper())
            have = totals.get(key, 0.0) + failed_totals.get(key, 0.0)
        if have + 1e-9 < want:
            out.append(signal)
    return out[-128:]


def _hold_fill_cursor_for_signals(st, signals, cursor_before):
    """Keep REST fill discovery behind an unresolved websocket signal.

    The websocket can report a match before the account-trades feed exposes
    it.  If the cycle commits a newer cursor in that window, the later REST row
    can fall behind the cursor and never be booked.  Hold at the earliest
    signal timestamp until REST covers it (or reports FAILED).
    """
    if not signals:
        return
    floors = []
    for signal in signals:
        try:
            ts = float(signal.get('matched_at') or 0.0)
        except (TypeError, ValueError, OverflowError):
            ts = 0.0
        if math.isfinite(ts) and ts > 0:
            floors.append(ts)
    if floors:
        floor = min(floors)
        st['last_trade_ts'] = (floor if cursor_before <= 0
                               else min(cursor_before, floor))
        if '_pending_ts' in st:
            st['_pending_ts'] = min(float(st['_pending_ts']), floor)
    else:
        # A signal without a timestamp cannot prove where it belongs.  Keep the
        # cursor where this cycle started rather than silently skipping it.
        st['last_trade_ts'] = cursor_before
        if '_pending_ts' in st:
            st['_pending_ts'] = min(float(st['_pending_ts']), cursor_before)


def _shutdown_managed_orders(client, st, ledger, heartbeat=None):
    """Cancel this desk's orders, verify, then stop the heartbeat."""
    scope = live.managed_tokens_from_state(st, ledger=ledger)
    n, confirmed = 0, False
    try:
        n, confirmed = live.cancel_open_orders_for_tokens(
            client, scope, ledger=ledger, cycle=st.get('cycle'),
            reason='shutdown_cancel', state=st)
    except Exception as exc:
        print('shutdown cancel raised:', type(exc).__name__, str(exc)[:160],
              flush=True)
    try:
        ledger.append(
            'shutdown_cancel',
            dict(cancelled=n, confirmed=confirmed, tokens=len(scope)),
            cycle=st.get('cycle'))
    except Exception as exc:
        print('shutdown cancel ledger event failed:', type(exc).__name__,
              str(exc)[:120], flush=True)
    finally:
        if heartbeat is not None:
            heartbeat.stop()
    print(f'shutdown: cancelled {n} managed order(s), confirmed={confirmed}; '
          'heartbeat backup will cancel any residual orders after timeout',
          flush=True)
    return n, confirmed


def _shutdown_or_exit(client, st, ledger, heartbeat=None):
    """Shut down the live loop; an unconfirmed cancel is a nonzero exit."""
    n, confirmed = _shutdown_managed_orders(client, st, ledger, heartbeat)
    if not confirmed:
        print('shutdown cancel was not confirmed; exiting nonzero', flush=True)
        raise SystemExit(2)
    return n, confirmed


def _state_defaults():
    st = live.load_state(strict=False)
    st.setdefault('_books_last', {})
    st.setdefault('tok_pairs', {})
    st.setdefault('quoted_tokens', [])
    return st


def _record_verified_client_identity(ledger, client):
    """Persist SDK wallet/signer evidence and fail closed when it is absent."""
    evidence = getattr(client, '_poly_weather_identity_evidence', None)
    if not isinstance(evidence, dict) or evidence.get('verified') is not True:
        raise RuntimeError('verified SDK client identity evidence is missing')
    return live.record_client_identity(ledger, client)


def _load_flatten_read_state(path, profile):
    """Read flatten state without creating, repairing, or renaming it."""
    if not os.path.exists(path):
        return {}
    if not os.path.isfile(path) or os.path.getsize(path) <= 0:
        raise ValueError('flatten state path is not a non-empty file')
    state = pmlib.load_json_strict(path)
    live._validate_live_state(state)
    if state.get('profile') not in (None, profile):
        raise ValueError(
            f'flatten state profile {state.get("profile")!r} != {profile!r}')
    for field, default in (('_books_last', {}), ('tok_pairs', {}),
                           ('quoted_tokens', [])):
        state.setdefault(field, default)
    return state


def cmd_audit_live(args):
    """Read-only reconciliation of the ledger with wallet endpoints."""
    state_path = str(args.state_path)
    profile_ok, profile_reason = live_profile_allowlist_status(args.profile)
    if not profile_ok:
        print('REFUSED: audit-live profile is not authorized ->', profile_reason)
        return 2
    path = str(args.ledger_path or default_ledger_path(state_path))
    identity_ok, identity_reason = _existing_live_identity_status(
        state_path, path, args.profile, strict_tail=True)
    if not identity_ok:
        print('REFUSED: audit-live canonical identity is invalid ->',
              identity_reason)
        return 2
    try:
        st = _load_existing_live_state(state_path, args.profile)
    except Exception as exc:
        print('REFUSED: audit-live state is invalid ->',
              type(exc).__name__, str(exc)[:160])
        return 2
    lock_path = os.environ.get('PM_LIVE_COMBINED_LOCK',
                               state_path + '.lock')
    lock_handle = None
    if os.path.exists(lock_path):
        lock_handle = acquire_live_lock(lock_path, write_pid=False)
        if lock_handle is None:
            print('REFUSED: another live_combined process holds', lock_path)
            return 2
    client = None
    try:
        client = live.build_client(True)
        funder = live._funder(client)
        if not funder:
            print('REFUSED: audit-live has no authenticated funder')
            return 2
        # repair=False is deliberate: audit-live must never truncate a partial
        # tail, append an audit result, or recover state.  It only reads.
        try:
            ledger = live_ledger.LiveLedger(
                path, wallet=funder, profile=args.profile, repair=False)
        except Exception as exc:
            print('audit-live ledger identity rejected:', type(exc).__name__,
                  str(exc)[:200], flush=True)
            return 2
        print(f'ledger: {path}  events={len(ledger.events())}', flush=True)
        try:
            result = live.audit_live_account(
                client, ledger, st, cycle=st.get('cycle'),
                recover_pending=False, record_result=False)
        except Exception as exc:
            print('audit-live failed closed:', type(exc).__name__,
                  str(exc)[:200], flush=True)
            return 2
        print(json.dumps(result, indent=1, default=str), flush=True)
        return 0 if result.get('ok') else 2
    finally:
        close = getattr(client, 'close', None)
        if callable(close):
            close()
        if lock_handle is not None:
            lock_handle.close()


def cmd_flatten_live(args):
    """Isolated emergency exit: cancel orders, then SELL open shares.

    This path intentionally bypasses strategy profitability gates, so live use
    requires a separate one-shot emergency confirmation plus the normal live
    unlock.  It never creates canonical state/ledger files, and dry-run is
    strictly read-only.
    """
    live_requested = bool(getattr(args, 'live', False))
    emergency_confirmed = bool(
        getattr(args, 'emergency_flatten_confirm', False))
    if live_requested and not getattr(args, 'confirm_live', False):
        print('REFUSED: --live --flatten requires --confirm-live')
        return 2
    if live_requested and not emergency_confirmed:
        print('REFUSED: live flatten requires --emergency-flatten-confirm; '
              'this bypasses strategy gates but still needs explicit unlock')
        return 2
    if live_requested:
        profile_ok, profile_reason = live_profile_allowlist_status(args.profile)
        if not profile_ok:
            print('REFUSED: live flatten profile is not authorized ->',
                  profile_reason)
            return 2
    if args.flatten_min_price is not None and not (
            0.0 <= float(args.flatten_min_price) <= 1.0):
        print('REFUSED: --flatten-min-price must be in [0, 1]')
        return 2

    state_path = str(args.state_path)
    path = str(args.ledger_path or default_ledger_path(state_path))
    if live_requested:
        live.require_live_unlocked()
        identity_ok, identity_reason = _existing_live_identity_status(
            state_path, path, args.profile, strict_tail=True)
        if not identity_ok:
            print('REFUSED: emergency flatten canonical identity is invalid ->',
                  identity_reason)
            return 2
        try:
            st = _load_existing_live_state(state_path, args.profile)
        except Exception as exc:
            print('REFUSED: emergency flatten state is invalid ->',
                  type(exc).__name__, str(exc)[:160])
            return 2
    else:
        try:
            st = _load_flatten_read_state(state_path, args.profile)
        except Exception as exc:
            print('REFUSED: dry-run flatten state is invalid ->',
                  type(exc).__name__, str(exc)[:160])
            return 2

    client = live.build_client(live_requested)
    lock_handle = None
    ledger = None
    try:
        if live_requested:
            lock_path = os.environ.get('PM_LIVE_COMBINED_LOCK',
                                       state_path + '.lock')
            lock_handle = acquire_live_lock(lock_path)
            if lock_handle is None:
                print('REFUSED: another live_combined process holds', lock_path)
                return 2
            funder = live._funder(client)
            if not funder:
                print('REFUSED: emergency flatten has no authenticated funder')
                return 2
            try:
                ledger = live_ledger.LiveLedger(
                    path, wallet=funder, profile=args.profile, repair=False)
            except Exception as exc:
                print('REFUSED: emergency flatten ledger is invalid ->',
                      type(exc).__name__, str(exc)[:200])
                return 2
            try:
                _record_verified_client_identity(ledger, client)
                ledger.record_run_started(
                    state_path=state_path, pid=os.getpid(),
                    executable='emergency_flatten',
                    config=dict(profile=args.profile, dry=False,
                                conditions=args.flatten_condition,
                                flatten_all=args.flatten_all,
                                slippage=args.flatten_slippage,
                                min_price=args.flatten_min_price,
                                order_type=args.flatten_order_type))
            except Exception as exc:
                print('REFUSED: emergency flatten authorization evidence '
                      'could not be recorded ->', type(exc).__name__,
                      str(exc)[:160])
                return 2
        else:
            # A dry-run may read an existing ledger for managed-token scope,
            # but it is never passed to the flatten helper and cannot write.
            if os.path.exists(path):
                try:
                    ledger = live_ledger.LiveLedger(
                        path, wallet=live._funder(client),
                        profile=args.profile, repair=False)
                except Exception as exc:
                    print('REFUSED: dry-run flatten ledger is invalid ->',
                          type(exc).__name__, str(exc)[:160])
                    return 2

        conditions = [c.lower() for c in args.flatten_condition] or None
        tokens = None
        if not conditions and not args.flatten_all:
            tokens = sorted(live.managed_tokens_from_state(st, ledger=ledger))
            if not tokens:
                print('REFUSED: --flatten has no managed token set; use '
                      '--flatten-condition or explicit --flatten-all')
                return 2
        if live_requested:
            ledger.append(
                'flatten_authorization',
                dict(
                    authorized=True,
                    mode='live_emergency_flatten',
                    confirm_live=True,
                    emergency_confirm=True,
                    live_unlock_verified=True,
                    profile=args.profile,
                    pid=os.getpid(),
                    flatten_all=bool(args.flatten_all),
                    conditions=args.flatten_condition,
                    token_scope_count=len(tokens or ()),
                    slippage=float(args.flatten_slippage),
                    min_price=(None if args.flatten_min_price is None
                               else float(args.flatten_min_price)),
                    order_type=args.flatten_order_type,
                    state_path=state_path,
                    ledger_path=path,
                    strategy_gates_exempt=True,
                ),
                key=('flatten_authorization', args.profile, os.getpid()))

        heartbeat = None
        if live_requested:
            heartbeat = _start_heartbeat_or_cancel(client, ledger, st)
        result = None
        try:
            result = live.flatten_positions(
                client,
                conditions=conditions,
                tokens=tokens,
                dry=not live_requested,
                slippage=args.flatten_slippage,
                min_price=args.flatten_min_price,
                order_type=args.flatten_order_type,
                ledger=ledger,
                cycle=max(1, int(st.get('cycle') or 0) + 1),
                wait_timeout_s=args.flatten_wait_seconds,
                state=st)
        finally:
            if live_requested:
                _n, shutdown_ok = _shutdown_managed_orders(
                    client, st, ledger, heartbeat=heartbeat)
                if not shutdown_ok and result is not None:
                    result = dict(
                        result, ok=False,
                        errors=list(result.get('errors') or []) + [
                            'flatten shutdown cancel was not confirmed'])
        if result is None:
            return 2
        if live_requested:
            ledger.recover_state(st)
            live.STATE_PATH = state_path
            live.save_state(st)
        return 0 if result.get('ok') else 2
    finally:
        close = getattr(client, 'close', None)
        if callable(close):
            close()
        if lock_handle is not None:
            lock_handle.close()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    defaults = preview.profile_defaults(preview.profile_from_argv(argv))
    args = build_parser(defaults).parse_args(argv)
    cfg = configure_profile(preview.config_from_args(args, base=defaults))
    live.STATE_PATH = args.state_path
    ledger_path = args.ledger_path or default_ledger_path(args.state_path)
    loader = ContextLoader(seed_bytes=max(1, int(args.seed_mb * 1024 * 1024)))

    if args.check_live_gates:
        profile_explicit = any(
            item == '--profile' or item.startswith('--profile=')
            for item in argv)
        profile_ready, profile_reason = live_profile_allowlist_status(args.profile)
        config_ready, config_reason = live_profile_config_status(
            args.profile, cfg)
        forward_ready, forward_reason = live_forward_gate_status(
            args.profile, profile_explicit)
        # A caller-supplied dry-run state must never satisfy a live gate.
        paper_ok, paper_reason = paper_config_status(args.profile)
        conclusion_ok, conclusion_reason = conclusion_ready()
        p4_ok, p4_reason = live_p4_evidence_status(
            args.state_path, ledger_path, args.profile)
        print(json.dumps(dict(
            profile=args.profile,
            profile_allowlist_ok=profile_ready,
            profile_allowlist_reason=profile_reason,
            frozen_profile_ok=config_ready,
            frozen_profile_reason=config_reason,
            forward_gates_ok=forward_ready,
            forward_gates_reason=forward_reason,
            paper_config_ok=paper_ok,
            paper_config_reason=paper_reason,
            conclusion_ready=conclusion_ok,
            conclusion_reason=conclusion_reason,
            p4_evidence_ok=p4_ok,
            p4_evidence_reason=p4_reason), indent=1))
        if (not profile_ready or not config_ready or not forward_ready
                or not paper_ok or not conclusion_ok or not p4_ok):
            raise SystemExit(2)
        return

    if args.show_config:
        show_config(cfg, loader)
        return

    if args.preflight:
        profile_ok, profile_reason = live_profile_allowlist_status(args.profile)
        if not profile_ok:
            print('REFUSED: preflight profile is not authorized ->',
                  profile_reason)
            raise SystemExit(2)
        key = live._env_private_key()
        if not key:
            print('REFUSED: --preflight needs PRIVATE_KEY or '
                  'POLYMARKET_PRIVATE_KEY (read-only; no order is sent)')
            raise SystemExit(2)
        client = live.build_client(True)
        try:
            ok = live.cmd_preflight(
                client, required_collateral=float(cfg['exposure']))
        finally:
            close = getattr(client, 'close', None)
            if callable(close):
                close()
        raise SystemExit(0 if ok else 2)

    if args.audit_live and (
            args.flatten or args.flatten_all or args.flatten_condition):
        print('REFUSED: use --audit-live separately from --flatten')
        raise SystemExit(2)
    if args.audit_live:
        raise SystemExit(cmd_audit_live(args))
    if args.flatten or args.flatten_all or args.flatten_condition:
        raise SystemExit(cmd_flatten_live(args))

    live_mode = bool(args.live)
    heartbeat = None
    if live_mode:
        if not args.confirm_live:
            print('REFUSED: --live requires --confirm-live')
            raise SystemExit(2)
        profile_ready, profile_reason = live_profile_allowlist_status(args.profile)
        if not profile_ready:
            print('REFUSED: live profile is not authorized ->', profile_reason)
            raise SystemExit(2)
        config_ready, config_reason = live_profile_config_status(
            args.profile, cfg)
        if not config_ready:
            print('REFUSED: live profile is not frozen ->', config_reason)
            raise SystemExit(2)
        # Always check the canonical paper state.  In live mode --shadow-state
        # is ignored for inventory, so it must not be usable as a gate bypass.
        paper_ok, paper_reason = paper_config_status(args.profile)
        if not paper_ok:
            print('REFUSED: paper config is not aligned ->', paper_reason)
            raise SystemExit(2)
        runtime_ok, runtime_reason = live_runtime_config_status(
            args.interval, args.redeem_every, args.merge, args.redeem)
        if not runtime_ok:
            print('REFUSED: live runtime does not match paper ->',
                  runtime_reason)
            raise SystemExit(2)
        profile_explicit = any(
            item == '--profile' or item.startswith('--profile=')
            for item in argv)
        forward_ready, forward_reason = live_forward_gate_status(
            args.profile, profile_explicit)
        if not forward_ready:
            print('REFUSED: forward profile is not live-eligible ->',
                  forward_reason)
            raise SystemExit(2)
        ready, reason = conclusion_ready()
        if not ready:
            print('REFUSED: conclusion is not ready ->', reason)
            raise SystemExit(2)
        live.require_live_unlocked()
        identity_ok, identity_reason = _existing_live_identity_status(
            args.state_path, ledger_path, args.profile, strict_tail=True)
        if not identity_ok:
            print('REFUSED: canonical live state/ledger identity is invalid ->',
                  identity_reason)
            raise SystemExit(2)
        p4_ok, p4_reason = live_p4_evidence_status(
            args.state_path, ledger_path, args.profile)
        if not p4_ok:
            print('REFUSED: P4 live evidence audit is not ready ->', p4_reason)
            raise SystemExit(2)
    elif args.confirm_live:
        print('note: --confirm-live ignored without --live (dry-run)')

    if live_mode:
        try:
            st = _load_existing_live_state(args.state_path, args.profile)
        except Exception as exc:
            print('REFUSED: live state cannot be loaded ->',
                  type(exc).__name__, str(exc)[:160])
            raise SystemExit(2)
    else:
        st = live.load_state(strict=False)
    if live_mode:
        prior_profile = st.get('profile')
        if prior_profile and str(prior_profile) != args.profile:
            print('REFUSED: live state belongs to profile '
                  f'{prior_profile!r}, not {args.profile!r}')
            raise SystemExit(2)
        st['profile'] = args.profile
    st.setdefault('_books_last', {})
    st.setdefault('tok_pairs', {})
    st.setdefault('quoted_tokens', [])
    if not args.no_prewarm:
        n = cs.load_prewarm(st)
        if n:
            print(f'prewarm_mid: {n} conditions loaded', flush=True)
    if live_mode:
        # Seed the stateful stable-3h gate from the canonical paper arm.  This
        # is read-only market history; positions and orders still come from the
        # authenticated live wallet below.
        paper_state = PAPER_STATES.get(args.profile)
        if paper_state and os.path.isdir(paper_state):
            load_paper_mid_history(st, paper_state)
            print(f'live mid history seeded from paper: {paper_state}', flush=True)
    if args.shadow_state:
        if live_mode:
            print('note: --shadow-state ignored in live mode')
        else:
            load_shadow_inventory(st, args.shadow_state)
    elif not live_mode and not args.no_shadow_state:
        # A dry run must mirror the selected profile by default.  Using an
        # empty inventory silently changes budget/event-cap/pair-completion
        # decisions and is not a paper/live parity rehearsal.
        paper_state = PAPER_STATES.get(args.profile)
        if paper_state and os.path.isdir(paper_state):
            load_shadow_inventory(st, paper_state)
            print(f'dry-run inventory: {paper_state}', flush=True)

    lock_handle = None
    if live_mode:
        lock_path = os.environ.get('PM_LIVE_COMBINED_LOCK',
                                   args.state_path + '.lock')
        lock_handle = acquire_live_lock(lock_path)
        if lock_handle is None:
            print('REFUSED: another live_combined process holds', lock_path)
            raise SystemExit(2)

    client = live.build_client(True) if live_mode else None
    ledger = None
    if live_mode:
        try:
            funder = live._funder(client)
            if not funder:
                print('REFUSED: live client has no authenticated funder')
                raise SystemExit(2)
            ledger = live_ledger.LiveLedger(
                ledger_path, wallet=funder, profile=args.profile,
                repair=False)
        except BaseException:
            _startup_cancel_managed(client, None, st,
                                    reason='ledger_load_failed')
            raise
        startup_failure_reason = 'startup_failed'
        try:
            ledger.record_run_started(
                state_path=args.state_path, pid=os.getpid(),
                executable='live_combined', config=cfg)
            _record_verified_client_identity(ledger, client)
            # Check the raw wallet scope BEFORE establishing a trade baseline
            # or cancelling/booking anything.  A shared/manual position outside
            # this desk's token set would otherwise be invisible to the budget
            # and to protective cancels, while still consuming real account
            # risk.
            startup_scope = live.managed_tokens_from_state(st, ledger=ledger)
            prior_snapshot = ledger.latest('position_snapshot')
            startup_snapshot = live.collect_account_snapshot(
                client, ledger=ledger, cycle=st.get('cycle'), phase='startup',
                record=False)
            try:
                startup_snapshot_guard = live.position_snapshot_guard(
                    prior_snapshot, startup_snapshot.get('positions') or (),
                    tokens=startup_scope, ledger=ledger)
            except Exception as exc:
                startup_snapshot_guard = dict(
                    reason='position listing could not be validated',
                    error=f'{type(exc).__name__}: {exc}')
            if startup_snapshot_guard:
                startup_failure_reason = 'startup_position_snapshot_refused'
                ledger.append('position_snapshot_guard',
                              startup_snapshot_guard, cycle=st.get('cycle'))
                print('REFUSED: position listing is incomplete or lost prior '
                      'managed inventory:', json.dumps(
                          startup_snapshot_guard, default=str), flush=True)
                raise SystemExit(2)
            ledger.record_position_snapshot(
                startup_snapshot.get('positions') or (),
                cycle=st.get('cycle'), phase='startup',
                balance=startup_snapshot.get('balance'),
                collateral_usd=startup_snapshot.get('collateral_usd'),
                open_orders=startup_snapshot.get('open_orders') or ())
            unmanaged = live.unmanaged_wallet_assets(
                startup_snapshot, startup_scope)
            # OPEN positions are not the whole wallet risk: a resolved but
            # unredeemed leg can still hold capital and will be invisible to
            # the OPEN inventory path.  Refuse an out-of-scope resolved leg too,
            # rather than silently leaving it unredeemed forever.
            resolved_rows = live.fetch_settlement_positions(
                client, user=startup_snapshot.get('user'))
            resolved_unmanaged = live.unmanaged_wallet_assets(
                dict(positions=resolved_rows, open_orders=[]), startup_scope)
            unmanaged['resolved_positions'] = resolved_unmanaged['positions']
            if (unmanaged['positions'] or unmanaged['orders']
                    or unmanaged['resolved_positions']):
                startup_failure_reason = 'startup_scope_refused'
                ledger.append(
                    'startup_scope_refused', unmanaged, cycle=st.get('cycle'))
                live.save_state(st)
                print('REFUSED: wallet contains OPEN assets outside this '
                      'desk\'s managed token set:',
                      json.dumps(unmanaged, default=str), flush=True)
                print('Use a dedicated live wallet, recover the matching '
                      'state, or explicitly flatten/adopt the assets before '
                      'starting.', flush=True)
                raise SystemExit(2)
            # Scope is clean, so an API-key-wide cancel-on-timeout can only
            # affect this desk.  Start it before fill recovery/audit; if either
            # fails and the immediate cancel also fails, the server heartbeat
            # remains the final cancel-all backstop.
            heartbeat = _start_heartbeat_or_cancel(client, ledger, st)
            live.baseline_trade_cursor(client, ledger, st)
            recovered = live.process_fill_batch(
                client, st, tok={}, ledger=ledger,
                cycle=max(1, int(st.get('cycle') or 0) + 1),
                pair_cap=1.0 - float(cs.COMBINED_CFG.get('min_edge', 0.02)),
                commit=False)
            if not recovered.get('protected', True):
                startup_failure_reason = 'startup_protective_cancel_failed'
                raise RuntimeError(
                    'startup fill protection failed; refusing to trade')
            if recovered['fills'] or recovered['pending']:
                print('startup fills recovered: confirmed={} pending={}'.format(
                    len(recovered['fills']), len(recovered['pending'])),
                    flush=True)
            startup_scope = live.managed_tokens_from_state(st, ledger=ledger)
            live.record_live_settlements(
                client, ledger, user=live._funder(client),
                cycle=st.get('cycle'), tokens=startup_scope)
            live.save_state(st)
            print(f'live ledger: {ledger_path}  events={len(ledger.events())}',
                  flush=True)
            audit = live.audit_live_account(
                client, ledger, st, cycle=st.get('cycle'), recover_pending=True)
            print('startup audit:', json.dumps(audit, default=str), flush=True)
            if not audit.get('ok'):
                startup_failure_reason = 'startup_audit_failed'
                live.save_state(st)
                print('REFUSED: live ledger/wallet reconciliation failed; '
                      'fix the errors above before placing orders')
                raise SystemExit(2)
            if audit.get('recovered_pending'):
                # The chain activity proves the tx, but the position view may
                # still be one API refresh behind.  Give the next cycle a clean
                # inventory snapshot before merging/redeeming the same
                # condition again.
                st['_pending_recovery_cooldown'] = 1
                live.save_state(st)
        except BaseException:
            # Cancel this desk's managed orders before re-raising.  If the
            # heartbeat was already started, stop it afterwards so the server
            # cancel-all deadline remains as the final backstop.  Unmanaged
            # assets are never touched by the scoped cancel.
            _startup_cancel_managed(client, ledger, st,
                                    reason=startup_failure_reason)
            if heartbeat is not None:
                heartbeat.stop()
            raise

    def one(allow_placement=True, fill_signals=None,
            fill_signal_source=None):
        try:
            out = run_cycle(client, live_mode, st, loader=loader, cfg=cfg,
                            do_merge=args.merge, do_redeem=args.redeem,
                            redeem_every=args.redeem_every,
                            dry_state_dir=(None if live_mode
                                           else args.shadow_state),
                            ledger=ledger,
                            placement_allowed=allow_placement,
                            fill_signals=fill_signals,
                            fill_signal_source=fill_signal_source,
                            runtime_gate=(lambda: live.live_unlocked())
                            if live_mode else None)
            result = summary(out)
            print(json.dumps(result, indent=1, default=str), flush=True)
            _write_json(args.json_out, result)
            return result
        finally:
            # Persist cursor/token/quote metadata even if a later part of the
            # cycle raises.  Otherwise a placed order or a successful protective
            # cancel could be forgotten and replayed next cycle.
            if live_mode:
                try:
                    live.save_state(st)
                except Exception as exc:
                    message = (
                        f'fatal live state-save failure: {type(exc).__name__}: '
                        f'{str(exc)[:160]}')
                    try:
                        ledger.append(
                            'state_save_failed',
                            dict(error=message, cycle=st.get('cycle')),
                            cycle=st.get('cycle'))
                    except Exception as ledger_exc:
                        print('state-save failure evidence could not be written:',
                              type(ledger_exc).__name__,
                              str(ledger_exc)[:120], flush=True)
                    raise LiveStatePersistenceError(message) from exc

    if not args.loop:
        try:
            one(allow_placement=(heartbeat.check if heartbeat else True))
        except LiveStatePersistenceError as exc:
            print(str(exc), '; cancelling managed orders and stopping', flush=True)
            raise SystemExit(2)
        finally:
            if live_mode:
                _n, confirmed = _shutdown_managed_orders(
                    client, st, ledger, heartbeat=heartbeat)
                if not confirmed:
                    raise SystemExit(2)
        if not live_mode:
            print('\nDRY RUN: nothing signed or sent. '
                  'Add --live --confirm-live to trade.')
        return

    fill_watcher = None
    if live_mode:
        if not args.no_fill_ws:
            try:
                fill_watcher = live_fill_watch.FillWatcher(
                    private_key=live._env_private_key(),
                    wallet=live._funder(client),
                    credentials=getattr(client, 'credentials', None))
                fill_watcher.start()
                print('fill websocket: starting (account-trades polling '
                      'remains authoritative)', flush=True)
                try:
                    ledger.append('fill_ws_started', fill_watcher.status(),
                                  cycle=st.get('cycle'))
                except Exception as exc:
                    print('fill websocket ledger start event failed:',
                          type(exc).__name__, str(exc)[:120], flush=True)
            except Exception as exc:
                fill_watcher = None
                print('fill websocket unavailable; using polling fallback:',
                      type(exc).__name__, str(exc)[:160], flush=True)

    end = time.time() + max(0.0, args.minutes) * 60.0
    stop_requested = threading.Event()

    def request_stop(signum, _frame):
        print(f'stop requested by signal {signum}; entering cancel/shutdown',
              flush=True)
        stop_requested.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    try:
        while time.time() < end and not stop_requested.is_set():
            started = time.time()
            allow_placement = (True if heartbeat is None
                               else heartbeat.check)
            fill_signals = (fill_watcher.drain_signals()
                            if fill_watcher is not None else [])
            try:
                one(allow_placement=allow_placement,
                    fill_signals=fill_signals,
                    fill_signal_source=(fill_watcher.drain_signals
                                        if fill_watcher is not None else None))
            except LiveStatePersistenceError as exc:
                print(str(exc), '; stopping and cancelling managed orders',
                      flush=True)
                raise SystemExit(2)
            except Exception as exc:
                print('cycle error:', type(exc).__name__, str(exc)[:160],
                      flush=True)
            spent = time.time() - started
            if spent < args.interval:
                woke = _wait_for_fill_or_stop(
                    stop_requested, fill_watcher, args.interval - spent)
                if woke:
                    print('fill websocket wake: running protective cycle now',
                          flush=True)
    finally:
        if fill_watcher is not None:
            stopped = fill_watcher.stop()
            try:
                ledger.append(
                    'fill_ws_stopped',
                    dict(stopped=stopped, **fill_watcher.status()),
                    cycle=st.get('cycle'))
            except Exception as exc:
                print('fill websocket ledger stop event failed:',
                      type(exc).__name__, str(exc)[:120], flush=True)
        if live_mode:
            _shutdown_or_exit(client, st, ledger, heartbeat=heartbeat)


if __name__ == '__main__':
    main()
