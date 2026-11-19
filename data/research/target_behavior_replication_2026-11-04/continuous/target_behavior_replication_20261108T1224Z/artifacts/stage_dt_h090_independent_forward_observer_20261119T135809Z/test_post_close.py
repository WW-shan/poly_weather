from __future__ import annotations

import json
import subprocess
from pathlib import Path

import post_close


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) + '\n', encoding='utf-8')


def test_terminal_decision_waits_without_marker(tmp_path):
    assert post_close.terminal_decision(tmp_path / 'TERMINAL.json') == 'WAITING'


def test_terminal_decision_rejects_data_incomplete(tmp_path):
    marker = tmp_path / 'TERMINAL.json'
    marker.write_text(json.dumps({'status': 'DATA_INCOMPLETE'}))
    assert post_close.terminal_decision(marker) == 'DATA_INCOMPLETE'


def test_terminal_decision_is_ready_only_for_complete(tmp_path):
    marker = tmp_path / 'TERMINAL.json'
    marker.write_text(json.dumps({'status': 'COMPLETE'}))
    assert post_close.terminal_decision(marker) == 'READY'


def test_terminal_decision_rejects_unknown_marker_status(tmp_path):
    marker = tmp_path / 'TERMINAL.json'
    marker.write_text(json.dumps({'status': 'RUNNING'}))
    assert post_close.terminal_decision(marker) == 'INVALID'


def test_command_plan_runs_preflight_before_evaluator(tmp_path):
    plan = post_close.command_plan(
        artifact=tmp_path / 'artifact', work_dir=tmp_path / 'work',
        stage_cj=tmp_path / 'stage_cj', h088=tmp_path / 'h088',
        evaluator_prereg=tmp_path / 'EVALUATOR_PREREG.json',
        lookback_start_ts=100, start_ts=200, max_end_ts=300,
    )
    names = [step['name'] for step in plan]
    assert names == ['settle', 'book_freeze', 'conversion_decode', 'input_preflight', 'evaluator']
    assert names.index('input_preflight') < names.index('evaluator')
    preflight = next(step for step in plan if step['name'] == 'input_preflight')
    command = preflight['command']
    assert '--prior-anchor-audit' in command
    assert '--conversions' not in command
    assert '--prior-anchor-audit-dir' in command
    assert str(tmp_path / 'h088' / 'H088_ANCHOR_AUDIT.json') in command
    evaluator = next(step for step in plan if step['name'] == 'evaluator')
    assert any(str(tmp_path / 'work') in str(part) for part in evaluator['command'])


def _preflight_fixture(passed=14, ready=True):
    names = sorted(post_close.REQUIRED_PREFLIGHT_CHECKS)
    return {
        'ready': ready, 'checks_passed': passed, 'checks_total': 14,
        'checks': [
            {'name': name, 'ok': index < passed}
            for index, name in enumerate(names)
        ],
    }


def test_preflight_requires_exact_fourteen_of_fourteen():
    good = _preflight_fixture()
    assert post_close.preflight_ready(good) is True
    assert post_close.preflight_ready({**good, 'checks_passed': 13}) is False
    missing = dict(good)
    missing['checks'] = good['checks'][:-1]
    assert post_close.preflight_ready(missing) is False
    assert post_close.preflight_ready({**good, 'checks_total': 15}) is False
    assert post_close.preflight_ready({**good, 'ready': False}) is False


def test_settle_gate_requires_two_identical_union_hashes_and_settled_artifact(tmp_path):
    settled = tmp_path / 'settled'
    settled.mkdir()
    _write_json(settled / 'REVALIDATION_MANIFEST.json', {
        'status': 'SETTLED', 'revalidated_artifact': True,
    })
    good = {
        'status': 'SETTLED',
        'revalidated_artifact': str(settled),
        'passes': [
            {'union_sha256': 'a' * 64},
            {'union_sha256': 'a' * 64},
        ],
    }
    assert post_close.settle_ready(good, settled) is True
    assert post_close.settle_ready({**good, 'passes': good['passes'][:1]}, settled) is False
    assert post_close.settle_ready({
        **good, 'passes': [{'union_sha256': 'a' * 64}, {'union_sha256': 'b' * 64}],
    }, settled) is False


def test_book_freeze_gate_rejects_post_end_rows_and_attempts():
    good = {'status': 'COMPLETE', 'cutoff_ts': 300,
            'books': {'excluded_rows': 0}, 'attempts': {'excluded_rows': 0}}
    assert post_close.book_freeze_ready(good) is True
    assert post_close.book_freeze_ready({
        **good, 'books': {'excluded_rows': 1}}) is False
    assert post_close.book_freeze_ready({
        **good, 'attempts': {'excluded_rows': 1}}) is False
    assert post_close.book_freeze_ready({
        **good, 'cutoff_ts': 299}, cutoff_ts=300) is False


def _fake_runner_factory(tmp_path, *, settle_rc=0, preflight_checks=14,
                         preflight_rc=0):
    calls: list[str] = []

    def runner(step):
        calls.append(step['name'])
        work = Path(step['work_dir'])
        if step['name'] == 'settle':
            if settle_rc:
                return subprocess.CompletedProcess(step['command'], settle_rc, '', 'fail')
            settled = work / 'settled_artifact'
            settled.mkdir(parents=True, exist_ok=True)
            _write_json(settled / 'REVALIDATION_MANIFEST.json', {
                'status': 'SETTLED', 'revalidated_artifact': True,
            })
            _write_json(work / 'settle' / 'SETTLE_SUMMARY.json', {
                'status': 'SETTLED',
                'revalidated_artifact': str(settled),
                'passes': [{'union_sha256': 'a' * 64},
                           {'union_sha256': 'a' * 64}],
            })
        elif step['name'] == 'book_freeze':
            settled = work / 'settled_artifact'
            _write_json(settled / 'BOOK_FREEZE.json', {
                'status': 'COMPLETE', 'cutoff_ts': 300,
                'books': {'excluded_rows': 0},
                'attempts': {'excluded_rows': 0},
            })
        elif step['name'] == 'conversion_decode':
            _write_json(work / 'conversions.json', [])
        elif step['name'] == 'input_preflight':
            _write_json(work / 'H082_INPUT_PREFLIGHT.json',
                        _preflight_fixture(preflight_checks, preflight_checks == 14))
            return subprocess.CompletedProcess(step['command'], preflight_rc, '', '')
        elif step['name'] == 'evaluator':
            _write_json(work / 'evaluator' / 'result.json', {
                'sample_status': 'COMPLETE', 'behavior_verdict': 'BEHAVIOR_GATES_NOT_MET',
            })
        return subprocess.CompletedProcess(step['command'], 0, '', '')

    return calls, runner


def _run(tmp_path, runner, *, terminal='COMPLETE'):
    artifact = tmp_path / 'artifact'
    artifact.mkdir(exist_ok=True)
    if terminal != 'MISSING':
        _write_json(artifact / 'TERMINAL.json', {'status': terminal})
    work = tmp_path / 'work'
    prereg = tmp_path / 'EVALUATOR_PREREG.json'
    _write_json(prereg, {'frozen_code': {}})
    prereg.with_name('PREREG_SHA256').write_text(
        __import__('hashlib').sha256(prereg.read_bytes()).hexdigest() + '\n',
        encoding='utf-8')
    return post_close.run_post_close(
        artifact=artifact, work_dir=work, stage_cj=tmp_path / 'stage_cj',
        h088=tmp_path / 'h088', evaluator_prereg=prereg,
        evaluator_output=work / 'evaluator', lookback_start_ts=100,
        start_ts=200, max_end_ts=300, command_runner=runner,
    )


def test_run_post_close_blocks_before_settle_when_terminal_incomplete(tmp_path):
    calls, runner = _fake_runner_factory(tmp_path)
    result = _run(tmp_path, runner, terminal='DATA_INCOMPLETE')
    assert result['status'] == 'DATA_INCOMPLETE'
    assert calls == []


def test_run_post_close_stops_at_failed_settle_before_evaluator(tmp_path):
    calls, runner = _fake_runner_factory(tmp_path, settle_rc=1)
    result = _run(tmp_path, runner)
    assert result['status'] == 'BLOCKED_SETTLE'
    assert calls == ['settle']


def test_run_post_close_stops_at_thirteen_of_fourteen_preflight(tmp_path):
    calls, runner = _fake_runner_factory(tmp_path, preflight_checks=13)
    result = _run(tmp_path, runner)
    assert result['status'] == 'BLOCKED_PREFLIGHT'
    assert calls == ['settle', 'book_freeze', 'conversion_decode', 'input_preflight']
    assert not (tmp_path / 'artifact' / 'EVALUATOR_CLAIM.json').exists()


def test_run_post_close_runs_evaluator_once_after_all_gates(tmp_path):
    calls, runner = _fake_runner_factory(tmp_path)
    result = _run(tmp_path, runner)
    assert result['status'] == 'COMPLETE'
    assert result['evaluator_runs'] == 1
    assert calls == ['settle', 'book_freeze', 'conversion_decode',
                     'input_preflight', 'evaluator']
    assert (tmp_path / 'artifact' / 'EVALUATOR_CLAIM.json').exists()
    assert (tmp_path / 'artifact' / 'EVALUATOR_DONE.json').exists()
    second = _run(tmp_path, runner)
    assert second['status'] == 'ALREADY_RUN'
    assert calls == ['settle', 'book_freeze', 'conversion_decode',
                     'input_preflight', 'evaluator']


def test_evaluator_prereg_requires_matching_sidecar(tmp_path):
    prereg = tmp_path / 'EVALUATOR_PREREG.json'
    _write_json(prereg, {'frozen_code': {}})
    assert post_close.prereg_sidecar_ready(prereg) is False
    prereg.with_name('PREREG_SHA256').write_text('0' * 64 + '\n')
    assert post_close.prereg_sidecar_ready(prereg) is False
    import hashlib
    prereg.with_name('PREREG_SHA256').write_text(
        hashlib.sha256(prereg.read_bytes()).hexdigest() + '\n')
    assert post_close.prereg_sidecar_ready(prereg) is True


def test_nonzero_preflight_receipt_stays_blocked_without_evaluator(tmp_path):
    calls, runner = _fake_runner_factory(
        tmp_path, preflight_checks=13, preflight_rc=2)
    result = _run(tmp_path, runner)
    assert result['status'] == 'BLOCKED_INPUT_PREFLIGHT'
    assert result['preflight']['checks_passed'] == 13
    assert calls == ['settle', 'book_freeze', 'conversion_decode', 'input_preflight']
    assert not (tmp_path / 'artifact' / 'EVALUATOR_CLAIM.json').exists()


def test_work_dir_inside_source_artifact_is_refused(tmp_path):
    calls, runner = _fake_runner_factory(tmp_path)
    artifact = tmp_path / 'artifact'
    artifact.mkdir(exist_ok=True)
    _write_json(artifact / 'TERMINAL.json', {'status': 'COMPLETE'})
    prereg = tmp_path / 'EVALUATOR_PREREG.json'
    _write_json(prereg, {'frozen_code': {}})
    import hashlib
    prereg.with_name('PREREG_SHA256').write_text(
        hashlib.sha256(prereg.read_bytes()).hexdigest() + '\n')
    result = post_close.run_post_close(
        artifact=artifact, work_dir=artifact / 'work',
        stage_cj=tmp_path / 'stage_cj', h088=tmp_path / 'h088',
        evaluator_prereg=prereg, lookback_start_ts=100, start_ts=200,
        max_end_ts=300, command_runner=runner)
    assert result['status'] == 'REFUSED_WORK_DIR'
    assert result['reason'] == 'work_dir_inside_source_artifact'
    assert calls == []
