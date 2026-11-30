#!/usr/bin/env python3
"""Prepare (but do not execute) the unchanged target-taker confirmation run."""
from __future__ import annotations

import argparse
import datetime as dt
import difflib
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
PARENT = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z'
SOURCE_RUN = PARENT / 'runs' / 'b272_taker_execution_20261129T142500Z'
SOURCE_FILES = {
    'PROTOCOL.md': 'PROTOCOL_PARENT.md',
    'SELECT_SIGNALS.py': 'SELECT_SIGNALS.py',
    'REPLAY_L2.py': 'REPLAY_L2.py',
    'AUDIT_PHASE5.py': 'AUDIT_PHASE5.py',
}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for block in iter(lambda: fh.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def iso(epoch: float) -> str:
    return dt.datetime.fromtimestamp(float(epoch), dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def patch_replay(text: str, *, run: Path, events: Path, universe: Path,
                 session: str, start: float, stop: float, admission: Path) -> str:
    replacements = {
        "RUN = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/b272_taker_execution_20261129T142500Z'":
            f"RUN = ROOT / '{run.relative_to(ROOT).as_posix()}'",
        "EVENTS = ROOT / 'data/tape/l2/events_20261129_b2723bf0687547efbc31243b1a042751.jsonl'":
            f"EVENTS = ROOT / '{events.relative_to(ROOT).as_posix()}'",
        "UNIVERSE = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/public_l2_admission_b272_20261129T134500Z/ACTIVE_TRADE_UNIVERSE_B272.json'":
            f"UNIVERSE = ROOT / '{universe.relative_to(ROOT).as_posix()}'",
        "SESSION = 'b2723bf0687547efbc31243b1a042751'": f"SESSION = '{session}'",
        'START = 1795950066.895935': f'START = {start!r}',
        'STOP = 1795960859.83474': f'STOP = {stop!r}',
        "'replay_scope': 'b272 admitted public L2; filtered deltas preserve only target-token changes'":
            "'replay_scope': 'target-active admitted public L2; filtered deltas preserve only target-token changes'",
        "'global_session_completeness_authority': 'data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/public_l2_admission_b272_20261129T134500Z/FINAL_ADMISSION_B272.json'":
            f"'global_session_completeness_authority': '{admission.relative_to(ROOT).as_posix()}/FINAL_ADMISSION.json'",
    }
    for old, new in replacements.items():
        if old not in text:
            raise SystemExit(f'REPLAY_L2 constant missing: {old[:80]}')
        text = text.replace(old, new)
    return text


def patch_audit(text: str, *, run: Path, admission: Path, session: str,
                start: float, stop: float) -> str:
    replacements = {
        "RUN = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/b272_taker_execution_20261129T142500Z'":
            f"RUN = ROOT / '{run.relative_to(ROOT).as_posix()}'",
        "AUDIT = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/public_l2_admission_b272_20261129T134500Z'":
            f"AUDIT = ROOT / '{admission.relative_to(ROOT).as_posix()}'",
        'START = 1795950066.895935': f'START = {start!r}',
        'STOP = 1795960859.83474': f'STOP = {stop!r}',
        "SESSION = 'b2723bf0687547efbc31243b1a042751'": f"SESSION = '{session}'",
        "(AUDIT / 'FINAL_ADMISSION_B272.json')": "(AUDIT / 'FINAL_ADMISSION.json')",
        "(AUDIT / 'ACTIVE_TRADE_UNIVERSE_B272.json')": "(AUDIT / 'FINAL_UNIVERSE.json')",
        "RUN / 'TARGET_ACTIVITY_B272.jsonl'": "RUN / 'TARGET_ACTIVITY_TARGET.jsonl'",
        "if name != 'b272_tape'": "if name != 'target_active_tape'",
        "prereg['inputs']['b272_tape']": "prereg['inputs']['target_active_tape']",
        "'global_b272_admission_pass'": "'global_target_active_admission_pass'",
        "'schema': 'poly_weather.b272_taker_execution_independent_audit_v1'": "'schema': 'poly_weather.target_active_taker_execution_independent_audit_v1'",
        "'scope_note': 'The filtered replay is target-scoped and its manifest coverage is intentionally not used as global session completeness; FINAL_ADMISSION_B272 is the authority.'": "'scope_note': 'The filtered replay is target-scoped and its manifest coverage is intentionally not used as global session completeness; FINAL_ADMISSION.json is the authority.'",
    }
    for old, new in replacements.items():
        if old not in text:
            raise SystemExit(f'AUDIT constant missing: {old[:80]}')
        text = text.replace(old, new)
    # Generalize the branch-specific gate assertion so the independent audit
    # accepts either an honest pass or an honest DATA_INCOMPLETE branch.
    old = """    'request_coverage_below_gate_as_expected': (\n        recomputed['request_coverage'] is not None\n        and recomputed['request_coverage'] < 0.50\n        and gate.get('status') == 'DATA_INCOMPLETE_REQUEST_COVERAGE'),"""
    new = """    'request_coverage_gate_consistent': (\n        recomputed['request_coverage'] is not None\n        and ((recomputed['request_coverage'] >= 0.50\n              and gate.get('status') in ('EXECUTION_GATE_PASSED', 'DATA_INCOMPLETE_SAMPLE'))\n             or (recomputed['request_coverage'] < 0.50\n                 and gate.get('status') == 'DATA_INCOMPLETE_REQUEST_COVERAGE'))),"""
    if old not in text:
        raise SystemExit('AUDIT branch assertion block missing')
    text = text.replace(old, new)
    return text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--session', required=True)
    ap.add_argument('--admission-dir', required=True)
    ap.add_argument('--events', required=True)
    ap.add_argument('--start', type=float, required=True)
    ap.add_argument('--stop', type=float, required=True)
    ap.add_argument('--run-id', required=True)
    args = ap.parse_args()
    session = str(args.session)
    admission = Path(args.admission_dir).resolve()
    events = Path(args.events).resolve()
    run = (PARENT / 'runs' / str(args.run_id)).resolve()
    if run.exists():
        raise SystemExit(f'run directory already exists: {run}')
    run.mkdir(parents=True)
    final_admission = json.loads((admission / 'FINAL_ADMISSION.json').read_text())
    if final_admission.get('session_id') != session or final_admission.get('status') != 'PASS':
        raise SystemExit('admission is not PASS for this session')
    universe = admission / 'FINAL_UNIVERSE.json'
    final_manifest_path = Path(final_admission['natural_session'].get('final_manifest_path', '')) if False else None

    source_text = {}
    for source_name, copy_name in SOURCE_FILES.items():
        src = SOURCE_RUN / source_name
        dst = run / copy_name
        source_text[source_name] = src.read_text()
        dst.write_bytes(src.read_bytes())
    replay_text = patch_replay(
        (run / 'REPLAY_L2.py').read_text(), run=run, events=events,
        universe=universe, session=session, start=args.start, stop=args.stop,
        admission=admission)
    (run / 'REPLAY_L2.py').write_text(replay_text)
    audit_text = patch_audit(
        (run / 'AUDIT_PHASE5.py').read_text(), run=run, admission=admission,
        session=session, start=args.start, stop=args.stop)
    (run / 'AUDIT_PHASE5.py').write_text(audit_text)
    # Preserve a precise diff showing only the session constants and the
    # predeclared branch-agnostic audit assertion changed.
    for source_name, copy_name in (('REPLAY_L2.py', 'REPLAY_L2.py'),
                                   ('AUDIT_PHASE5.py', 'AUDIT_PHASE5.py')):
        diff = difflib.unified_diff(
            source_text[source_name].splitlines(keepends=True),
            (run / copy_name).read_text().splitlines(keepends=True),
            fromfile=f'b272/{source_name}', tofile=f'{run.name}/{copy_name}')
        (run / f'{copy_name}.diff').write_text(''.join(diff))
    # The copied selector is byte-identical to the frozen implementation.
    protocol_wrapper = f'''# Target-Active Target-Taker Execution — Confirmation

- Status: PREREGISTERED; not run
- Production: NO-GO
- Live orders signed/submitted: 0 / 0
- Session: `{session}`
- Start: `{iso(args.start)}`
- Stop: `{iso(args.stop)}`

The unchanged frozen protocol is copied byte-for-byte as `PROTOCOL_PARENT.md`
(SHA-256 `{sha(run / 'PROTOCOL_PARENT.md')}`). This run changes only the
session/event/universe/start/stop constants and output paths. The signal rule,
primary delay, diagnostic delays, fee model, fill model and gates are unchanged.
'''
    (run / 'PROTOCOL.md').write_text(protocol_wrapper)

    tape_sha = sha(events)
    inputs = {
        'target_active_tape': {
            'path': events.relative_to(ROOT).as_posix(), 'sha256': tape_sha,
            'bytes': events.stat().st_size,
        },
        'target_active_final_admission': {
            'path': (admission / 'FINAL_ADMISSION.json').relative_to(ROOT).as_posix(),
            'sha256': sha(admission / 'FINAL_ADMISSION.json'),
        },
        'target_active_replay_gate': {
            'path': (admission / 'REPLAY_GATE.json').relative_to(ROOT).as_posix(),
            'sha256': sha(admission / 'REPLAY_GATE.json'),
        },
        'target_active_universe': {
            'path': universe.relative_to(ROOT).as_posix(),
            'sha256': sha(universe),
        },
        'selector_implementation': {
            'path': 'scripts/d40_select_signals.py',
            'sha256': sha(ROOT / 'scripts/d40_select_signals.py'),
        },
        'selector_test': {
            'path': 'scripts/test_d40_select_signals.py',
            'sha256': sha(ROOT / 'scripts/test_d40_select_signals.py'),
        },
        'lifecycle_script': {
            'path': 'scripts/target_order_lifecycle_audit.py',
            'sha256': sha(ROOT / 'scripts/target_order_lifecycle_audit.py'),
        },
    }
    prereg = {
        'schema': 'poly_weather.target_active_taker_execution_prereg_v1',
        'experiment_id': str(args.run_id),
        'created_utc': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'session_id': session,
        'production': 'NO-GO',
        'execution': {
            'book': 'latest ready non-synthetic full-depth target-active L2 state whose applied server and receive timestamps are <= decision',
            'primary_delay_seconds': 30,
            'diagnostic_delays_seconds': [5, 15, 60],
            'fill_semantics': 'FOK within fixed limit and visible causal depth',
            'price': 'visible ask plus one tick, capped at 1 cent adverse versus target VWAP',
            'size': 'target observed shares capped by shared visible depth',
            'fees': 'public point-in-time Weather schedule',
            'inventory': 'select-only',
        },
        'signal_rule': {
            'side': 'BUY',
            'leg': 'YES',
            'vwap_max_exclusive': 0.30,
            'prior_maker_lookback_seconds': 3600,
        },
        'gates': {
            'minimum_request_coverage': 0.50,
            'minimum_fills': 100,
            'fee_schedule_coverage': 1.0,
            'causal_book_depth_reconciliation': 1.0,
            'limit_and_shared_depth_audit': 1.0,
        },
        'prohibitions': [
            'no credentials', 'no private APIs', 'no order signing or submission',
            'no settlement or PnL inference', 'no maker queue claim',
            'no threshold relaxation', 'no parameter search',
        ],
        'audit_generalization': 'The branch-specific b272 assertion that coverage must be below 0.50 is replaced by a predeclared consistency assertion; it accepts either honest coverage result and never changes a gate.',
        'inputs': inputs,
        'source_hashes': {
            'protocol': sha(SOURCE_RUN / 'PROTOCOL.md'),
            'selector': sha(SOURCE_RUN / 'SELECT_SIGNALS.py'),
            'replay': sha(SOURCE_RUN / 'REPLAY_L2.py'),
            'audit': sha(SOURCE_RUN / 'AUDIT_PHASE5.py'),
        },
    }
    write_json(run / 'PREREG.json', prereg)
    (run / 'PREREG.sha256').write_text(
        f"{sha(run / 'PREREG.json')}  PREREG.json\n")
    (run / 'ACTIVITY_COMMAND.txt').write_text(
        'python3 scripts/collect_wallet_activity.py \\\n'
        '  --user 0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d \\\n'
        f'  --start {iso(args.start)} \\\n'
        f'  --end {iso(args.stop)} \\\n'
        f'  --out {run.relative_to(ROOT).as_posix()}/TARGET_ACTIVITY_TARGET.jsonl \\\n'
        f'  --receipt {run.relative_to(ROOT).as_posix()}/TARGET_ACTIVITY_RECEIPT.json\n')
    (run / 'CHAIN_COMMAND.txt').write_text(
        'python3 scripts/target_order_lifecycle_audit.py \\\n'
        f'  --activity {run.relative_to(ROOT).as_posix()}/TARGET_ACTIVITY_TARGET.jsonl \\\n'
        f'  --start-date {iso(args.start)[:10]} \\\n'
        f'  --end-date {iso(args.stop)[:10]} \\\n'
        '  --rpc-url https://polygon-bor-rpc.publicnode.com \\\n'
        '  --proxy http://127.0.0.1:10808 \\\n'
        '  --chunk-size 5000 \\\n'
        f'  --output-dir {run.relative_to(ROOT).as_posix()}/chain_lifecycle\n')
    (run / 'SELECT_SIGNALS_COMMAND.txt').write_text(
        'python3 SELECT_SIGNALS.py \\\n'
        '  --orders chain_lifecycle/orders.jsonl \\\n'
        '  --activity TARGET_ACTIVITY_TARGET.jsonl \\\n'
        f'  --start-epoch {args.start!r} \\\n'
        f'  --stop-epoch {args.stop!r} \\\n'
        '  --output-dir .\n')
    (run / 'REPLAY_COMMAND.txt').write_text('python3 REPLAY_L2.py\n')
    (run / 'AUDIT_COMMAND.txt').write_text('python3 AUDIT_PHASE5.py\n')
    write_json(run / 'RUN_STATUS.json', {
        'schema': 'poly_weather.target_active_taker_run_status_v1',
        'experiment_id': str(args.run_id),
        'session_id': session,
        'status': 'PREREGISTERED',
        'production': 'NO-GO',
        'orders_submitted': 0,
        'live_account_orders_signed': 0,
        'credentials_read': False,
        'created_utc': prereg['created_utc'],
    })
    print(json.dumps({
        'run_dir': str(run), 'prereg_sha256': sha(run / 'PREREG.json'),
        'protocol_parent_sha256': prereg['source_hashes']['protocol'],
        'tape_sha256': tape_sha,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
