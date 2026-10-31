#!/usr/bin/env python3
"""Predeclared 24h/72h checkpoint for the target-like v4 paper arm.

This is deliberately separate from the formal 30-day target-replication gate.
It produces an early research verdict and, on a hard stop, pauses v4 with
SIGSTOP so an obviously non-viable arm does not consume the full window.
"""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
RESEARCH = ROOT / 'data/research/target_replication_2026-10-30'
ARM = 'shadow_target_like_q8090_low5070_v4'
STATE_DIR = ROOT / 'data' / ARM
PILOT_PATH = RESEARCH / 'P2_PILOT_V4_72H.json'
PREREG_PATH = RESEARCH / 'P2_PREREG.json'
EARLY_REPORT = RESEARCH / 'P2_PILOT_V4_24H_REPORT.json'
REPORT = RESEARCH / 'P2_PILOT_V4_72H_REPORT.json'
MARKOUT = RESEARCH / 'P2_PILOT_V4_72H_MARKOUT.json'
LOCK = RESEARCH / '.target_v4_checkpoint.lock'

HARD_LIMITS = dict(
    max_quotes=200,
    max_open_exposure=500.0,
    max_residual=100.0,
    max_city=100.0,
    max_event=20.0,
    max_pair_cost=1.0,
)


def parse_epoch(value):
    if isinstance(value, bool):
        raise ValueError('timestamp must not be boolean')
    try:
        epoch = float(value)
    except (TypeError, ValueError, OverflowError):
        try:
            epoch = dt.datetime.strptime(
                str(value), '%Y-%m-%dT%H:%M:%SZ').replace(
                    tzinfo=dt.timezone.utc).timestamp()
        except Exception as exc:
            raise ValueError(f'invalid UTC timestamp: {value!r}') from exc
    if not (epoch > 0) or not float(epoch) == float(epoch):
        raise ValueError(f'invalid UTC timestamp: {value!r}')
    return float(epoch)


def iso_utc(epoch):
    return dt.datetime.fromtimestamp(
        float(epoch), dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _number(metrics, key, default=0.0):
    value = metrics.get(key, default)
    if isinstance(value, bool):
        raise ValueError(f'{key} must be numeric')
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{key} must be numeric') from exc
    if value != value or value in (float('inf'), float('-inf')):
        raise ValueError(f'{key} must be finite')
    return value


def _hard_limit_reasons(metrics):
    reasons = []
    if _number(metrics, 'fresh_yes_initiations') > 0:
        reasons.append('hard limit: fresh YES initiation')
    if _number(metrics, 'unbacked_completions') > 0:
        reasons.append('hard limit: unbacked completion')
    if _number(metrics, 'pair_cost_violations') > 0:
        reasons.append('hard limit: pair-cost violation')
    if _number(metrics, 'max_pair_cost') > HARD_LIMITS['max_pair_cost'] + 1e-9:
        reasons.append('hard limit: max pair cost > 1')
    if _number(metrics, 'audited_peak_quotes') > HARD_LIMITS['max_quotes']:
        reasons.append('hard limit: quote count')
    if _number(metrics, 'audited_peak_open_exposure') > HARD_LIMITS['max_open_exposure'] + 1e-9:
        reasons.append('hard limit: open exposure')
    if _number(metrics, 'audited_peak_residual') > HARD_LIMITS['max_residual'] + 1e-9:
        reasons.append('hard limit: residual exposure')
    if _number(metrics, 'audited_peak_city_cost') > HARD_LIMITS['max_city'] + 1e-9:
        reasons.append('hard limit: city cost')
    if _number(metrics, 'audited_peak_event_cost') > HARD_LIMITS['max_event'] + 1e-9:
        reasons.append('hard limit: event cost')
    return reasons


def pilot_verdict(metrics, policy):
    """Return HARD_STOP, CONTINUE, or WATCH from the 72h predeclared policy."""
    hard = _hard_limit_reasons(metrics)
    hs = policy['hard_stop']
    if hs.get('require_continuity') and metrics.get('continuity_ok') is not True:
        hard.append('continuity failed')
    fills = int(_number(metrics, 'fills'))
    events = int(_number(metrics, 'realized_events'))
    realized = _number(metrics, 'realized')
    maxdd = _number(metrics, 'maxdd')
    if fills < int(hs['min_fills']):
        hard.append(f'fills below early floor ({fills} < {hs["min_fills"]})')
    if events < int(hs['min_realized_events']):
        hard.append(f'realized events below early floor ({events} < {hs["min_realized_events"]})')
    if realized < float(hs['min_realized_usd']):
        hard.append(f'realized loss exceeds early floor (${realized:.2f})')
    if maxdd > float(hs['max_drawdown_usd']):
        hard.append(f'realized drawdown exceeds early floor (${maxdd:.2f})')
    if fills >= int(hs['min_fills']):
        cov10 = _number(metrics, 'markout_10m_coverage')
        if cov10 < float(hs['min_markout_10m_coverage']):
            hard.append(f'10m markout coverage too low ({cov10:.1%})')
        med10 = metrics.get('markout_10m_median')
        med1h = metrics.get('markout_1h_median')
        if med10 is None or med1h is None:
            hard.append('markout medians missing')
        else:
            if float(med10) < float(hs['max_markout_10m_median_drop']):
                hard.append(f'10m markout too negative ({float(med10):+.4f})')
            if float(med1h) < float(hs['max_markout_1h_median_drop']):
                hard.append(f'1h markout too negative ({float(med1h):+.4f})')

    cont = []
    cs = policy['continue']
    if fills < int(cs['min_fills']):
        cont.append(f'fills below continue floor ({fills} < {cs["min_fills"]})')
    if events < int(cs['min_realized_events']):
        cont.append(f'realized events below continue floor ({events} < {cs["min_realized_events"]})')
    if realized < float(cs['min_realized_usd']):
        cont.append('realized is not positive')
    if _number(metrics, 'pair_completion') < float(cs['min_pair_completion']):
        cont.append('condition-level pair completion below 50%')
    if _number(metrics, 'merge_share') < float(cs['min_merge_share']):
        cont.append('merge/buy shares below 15%')
    if int(_number(metrics, 'pos_days')) < int(cs['min_positive_days']):
        cont.append('too few positive realized days')
    if _number(metrics, 'maxdd') > float(cs['max_drawdown_usd']):
        cont.append('realized drawdown above continue floor')
    if _number(metrics, 'markout_10m_coverage') < float(cs['min_markout_10m_coverage']):
        cont.append('10m markout coverage below 80%')
    med10 = metrics.get('markout_10m_median')
    med1h = metrics.get('markout_1h_median')
    if med10 is None or float(med10) < float(cs['min_markout_10m_median']):
        cont.append('10m markout median below 0')
    if med1h is None or float(med1h) < float(cs['min_markout_1h_median']):
        cont.append('1h markout median below -0.5c')

    verdict = 'HARD_STOP' if hard else ('CONTINUE' if not cont else 'WATCH')
    return dict(verdict=verdict, hard_reasons=hard, continue_reasons=cont)


def early_verdict(metrics, policy):
    flags = _hard_limit_reasons(metrics)
    er = policy['early_red_flags']
    if er.get('require_continuity') and metrics.get('continuity_ok') is not True:
        flags.append('continuity failed')
    if int(_number(metrics, 'fills')) < int(er['min_fills']):
        flags.append('too few fills for the first 24h')
    if _number(metrics, 'realized') < float(er['min_realized_usd']):
        flags.append('realized loss above early warning floor')
    if _number(metrics, 'maxdd') > float(er['max_drawdown_usd']):
        flags.append('realized drawdown above early warning floor')
    if flags:
        return dict(verdict='RED_FLAG', reasons=flags)
    if int(_number(metrics, 'fills')) >= 15 and _number(metrics, 'realized') >= 0:
        return dict(verdict='ON_PACE', reasons=[])
    return dict(verdict='WATCH', reasons=['early sample is not yet decisive'])


def _file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write_json(path, payload):
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(payload, indent=1, sort_keys=True, allow_nan=False) + '\n')
    os.replace(tmp, path)


def _read_pid(state_dir=None):
    pids = ROOT / '.pids'
    try:
        for line in pids.read_text().splitlines():
            if line.startswith(ARM + ' '):
                pid = int(line.split(None, 1)[1])
                os.kill(pid, 0)
                return pid
    except (OSError, ValueError):
        return None
    return None


def _pause(pid):
    os.kill(int(pid), signal.SIGSTOP)


def _resume(pid):
    os.kill(int(pid), signal.SIGCONT)


def _collect_metrics(prereg, state_dir, cutoff_epoch, markout_path=None):
    import target_replication_gate as gate
    expected_markout = _file_sha(markout_path) if markout_path else None
    return gate.collect_metrics(
        str(state_dir), since=parse_epoch(prereg['since']),
        now=float(cutoff_epoch), deadline=parse_epoch(prereg['deadline']),
        cap=prereg['cap'], settle_lag_hours=prereg['settle_lag_hours'],
        heartbeat_path=prereg['heartbeat_path'],
        max_gap_seconds=prereg['max_gap_seconds'],
        hard_limits=prereg['hard_limits'], markout_path=markout_path,
        expected_state_config_sha256=prereg['state_config_sha256'],
        expected_markout_sha256=expected_markout,
        expected_code_sha256=prereg['code_sha256'])


def _make_markout(prereg, state_dir, since_iso, cutoff_iso, out_path):
    cfg = prereg['config']
    cmd = [
        sys.executable, str(SCRIPTS / 'adverse_selection.py'),
        '--dir', str(state_dir), '--since', since_iso, '--until', cutoff_iso,
        '--json', str(out_path), '--books', cfg['books_file'],
        '--empty-books', cfg['empty_books_file'], '--top', '1',
    ]
    result = subprocess.run(
        cmd, cwd=ROOT, text=True, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(
            'markout generation failed: ' + (result.stderr or result.stdout).strip())


def _report_payload(*, stage, verdict, metrics, policy, prereg, cutoff_epoch,
                    action, pilot_path, prereg_path, state_dir,
                    markout_path=None, extra=None):
    payload = dict(
        schema_version=1,
        kind='target_v4_pilot_checkpoint_report_v1',
        stage=stage,
        arm=ARM,
        generated_utc=iso_utc(time.time()),
        cutoff_utc=iso_utc(cutoff_epoch),
        verdict=verdict,
        action=action,
        metrics=metrics,
        policy=policy,
        prereg_sha256=_file_sha(prereg_path),
        pilot_policy_sha256=_file_sha(pilot_path),
        state_sha256=_file_sha(Path(state_dir) / 'state.json'),
        events_sha256=_file_sha(Path(state_dir) / 'events.jsonl'),
        markout_sha256=(_file_sha(markout_path) if markout_path else None),
        formal_gate_unchanged=True,
        production_decision='NO-GO',
    )
    if extra:
        payload.update(extra)
    return payload


def tick(*, pilot_path, prereg_path, state_dir, now=None,
         read_pid_fn=None, pause_fn=None, resume_fn=None,
         collect_metrics_fn=None, make_markout_fn=None,
         sleep_fn=time.sleep):
    """Run any due 24h/72h checkpoint. Returns the 72h report or None."""
    pilot_path = Path(pilot_path)
    prereg_path = Path(prereg_path)
    state_dir = Path(state_dir)
    policy = json.loads(pilot_path.read_text())
    prereg = json.loads(prereg_path.read_text())
    now = time.time() if now is None else float(now)
    read_pid_fn = read_pid_fn or _read_pid
    pause_fn = pause_fn or _pause
    resume_fn = resume_fn or _resume
    collect_metrics_fn = collect_metrics_fn or _collect_metrics
    make_markout_fn = make_markout_fn or _make_markout

    early_path = pilot_path.parent / 'P2_PILOT_V4_24H_REPORT.json'
    report_path = pilot_path.parent / 'P2_PILOT_V4_72H_REPORT.json'
    early_at = parse_epoch(policy['early_report_at'])
    report_at = parse_epoch(policy['report_at'])

    if now >= early_at and not early_path.exists():
        metrics = collect_metrics_fn(
            prereg, state_dir, min(now, report_at), None)
        early = early_verdict(metrics, policy)
        early_payload = _report_payload(
            stage='24H', verdict=early['verdict'], metrics=metrics,
            policy=policy, prereg=prereg, cutoff_epoch=min(now, report_at),
            action='NO_ACTION_EARLY', pilot_path=pilot_path,
            prereg_path=prereg_path, state_dir=state_dir,
            extra={'early_reasons': early['reasons']})
        _write_json(early_path, early_payload)

    if now < report_at or report_path.exists():
        return None

    pid = read_pid_fn(state_dir)
    paused = False
    keep_paused = False
    action = 'NO_PID_ERROR'
    cutoff_epoch = float(now)
    try:
        if pid is None:
            raise RuntimeError('v4 arm PID is missing; refusing an unfrozen checkpoint')
        pause_fn(pid)
        paused = True
        sleep_fn(1.0)
        cutoff_epoch = float(now)
        markout_path = report_path.parent / 'P2_PILOT_V4_72H_MARKOUT.json'
        make_markout_fn(
            prereg=prereg, state_dir=state_dir,
            since_iso=prereg['since'], cutoff_iso=iso_utc(cutoff_epoch),
            out_path=str(markout_path))
        metrics = collect_metrics_fn(
            prereg, state_dir, cutoff_epoch, str(markout_path))
        decision = pilot_verdict(metrics, policy)
        if decision['verdict'] == 'HARD_STOP':
            keep_paused = True
            action = 'PAUSED_HARD_STOP'
        else:
            resume_fn(pid)
            paused = False
            action = 'RESUMED'
        payload = _report_payload(
            stage='72H', verdict=decision['verdict'], metrics=metrics,
            policy=policy, prereg=prereg, cutoff_epoch=cutoff_epoch,
            action=action, pilot_path=pilot_path, prereg_path=prereg_path,
            state_dir=state_dir, markout_path=str(markout_path),
            extra={'hard_reasons': decision['hard_reasons'],
                   'continue_reasons': decision['continue_reasons']})
        _write_json(report_path, payload)
        return payload
    except Exception as exc:
        error_path = report_path.with_name(report_path.name + '.error')
        payload = _report_payload(
            stage='72H', verdict='ERROR', metrics={},
            policy=policy, prereg=prereg, cutoff_epoch=cutoff_epoch,
            action='RESUMED_AFTER_ERROR',
            pilot_path=pilot_path, prereg_path=prereg_path,
            state_dir=state_dir,
            extra={'error': f'{type(exc).__name__}: {exc}',
                   'traceback': traceback.format_exc()})
        _write_json(error_path, payload)
        raise
    finally:
        if paused and not keep_paused:
            try:
                resume_fn(pid)
            except Exception:
                pass


def _lock():
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    fh = open(LOCK, 'a+')
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    return fh


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pilot', default=str(PILOT_PATH))
    ap.add_argument('--prereg', default=str(PREREG_PATH))
    ap.add_argument('--state-dir', default=str(STATE_DIR))
    ap.add_argument('--now', default=None, help='manual UTC timestamp for testing')
    a = ap.parse_args()
    lock = _lock()
    if lock is None:
        print('checkpoint already running', flush=True)
        return 0
    try:
        now = parse_epoch(a.now) if a.now else time.time()
        report = tick(
            pilot_path=a.pilot, prereg_path=a.prereg,
            state_dir=a.state_dir, now=now)
        if report is None:
            print('checkpoint not due or already complete', flush=True)
        else:
            print(json.dumps({
                'verdict': report['verdict'],
                'action': report['action'],
                'cutoff_utc': report['cutoff_utc'],
            }, sort_keys=True), flush=True)
    finally:
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        lock.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
