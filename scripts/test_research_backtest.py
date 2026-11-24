import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import research_backtest as rb


def test_frozen_scenarios_cover_core_layered_pair_and_queue_stress():
    scenarios = rb.load_scenarios(rb.DEFAULT_SCENARIOS)

    names = {row['name'] for row in scenarios}
    assert names == {
        'core_080_090_q1',
        'core_080_090_q3',
        'layered_080_095_q1',
        'layered_080_095_q3',
        'layered_no_pair_q3',
    }
    by_name = {row['name']: row for row in scenarios}
    assert by_name['core_080_090_q1']['max_leg'] == 0.90
    assert by_name['core_080_090_q1']['no_yes_init'] is True
    assert by_name['layered_080_095_q3']['base_size'] == 300
    assert by_name['layered_080_095_q3']['premium_size'] == 100
    assert by_name['layered_080_095_q3']['premium_min'] == 0.90
    assert by_name['layered_080_095_q3']['queue_mult'] == 3
    assert by_name['layered_no_pair_q3']['pair_at_cap'] is False


def test_replay_command_is_historical_and_uses_settlement_buffer(tmp_path):
    scenario = rb.load_scenarios(rb.DEFAULT_SCENARIOS)[0]
    window = rb.Window(
        name='validation',
        quote_start='2026-10-21T00:00:00Z',
        quote_end='2026-10-28T00:00:00Z',
        settle_end='2026-10-31T00:00:00Z',
    )

    cmd = rb.build_replay_command(
        python='/usr/bin/python3', root=Path('/repo'), scenario=scenario,
        window=window, out=tmp_path / 'result.json',
        books=Path('/repo/data/tape/books.jsonl'),
        gt=Path('/repo/data/tape/gt.jsonl'),
        trades=Path('/repo/data/tape/trades.jsonl'),
        universe=Path('/repo/data/tape/universe_hist.jsonl'),
        current_universe=Path('/repo/data/tape/universe.json'),
        universe_old=Path('/repo/data/tape/universe_old.json'),
        settled=Path('/repo/data/settled_cache.json'))

    joined = ' '.join(cmd)
    assert '/repo/scripts/combined_historical_replay.py' in joined
    assert '--start 2026-10-21T00:00:00Z' in joined
    assert '--end 2026-10-31T00:00:00Z' in joined
    assert '--max-end 2026-10-28T00:00:00Z' in joined
    assert '--settle-cutoff 2026-10-31T00:00:00Z' in joined
    assert '--q-min-leg 0.80' in joined
    assert '--q-max-leg 0.9' in joined or '--q-max-leg 0.90' in joined
    assert '--queue-mult 1.0' in joined
    assert '--sweep-dedup' in joined
    assert '--q-no-only' in cmd
    assert '--gate' not in cmd
    assert 'forward' not in joined.lower()
    assert cmd[cmd.index('--family') + 1] == 'highest'
    assert cmd[cmd.index('--universe-hist-file') + 1] == '/repo/data/tape/universe_hist.jsonl'
    assert cmd[cmd.index('--universe-file') + 1] == '/repo/data/tape/universe.json'
    assert cmd[cmd.index('--universe-old-file') + 1] == '/repo/data/tape/universe_old.json'


def test_replay_command_requires_jsonl_history_separate_from_current_universe(tmp_path):
    scenario = rb.load_scenarios(rb.DEFAULT_SCENARIOS)[0]
    window = rb.Window(
        name='validation', quote_start='2026-10-21T00:00:00Z',
        quote_end='2026-10-28T00:00:00Z',
        settle_end='2026-10-31T00:00:00Z')
    cmd = rb.build_replay_command(
        python='/usr/bin/python3', root=Path('/repo'), scenario=scenario,
        window=window, out=tmp_path / 'result.json',
        books=Path('/repo/books'), gt=Path('/repo/gt'),
        trades=Path('/repo/trades'), universe=Path('/repo/history.jsonl'),
        current_universe=Path('/repo/current.json'),
        universe_old=Path('/repo/old.json'), settled=Path('/repo/settled'))
    assert cmd[cmd.index('--universe-hist-file') + 1] == '/repo/history.jsonl'
    assert cmd[cmd.index('--universe-file') + 1] == '/repo/current.json'
    assert cmd[cmd.index('--universe-old-file') + 1] == '/repo/old.json'
    # The history input is JSONL; current/old are JSON arrays used only as
    # asset lookup sidecars by combined_historical_replay.
    assert '--family' in cmd


def test_parse_replay_extracts_only_auditable_summary(tmp_path):
    path = tmp_path / 'replay.json'
    payload = {
        'name': 'combined_true_replay',
        'summary': {
            'fills': 12,
            'buy_cost': 100.0,
            'settle_pnl': 4.0,
            'total': 4.0,
            'realized_total': 4.0,
            'maxdd_mkt_cost': 3.0,
            'maxdd_mkt': 12.0,
            'maxdd_mkt_last_mid': 8.0,
            'fresh_book_coverage_avg': 0.5,
            'stale_book_cost_max': 7.0,
            'settlement_coverage': 1.0,
            'unresolved_cost': 0.0,
            'max_inv': 80.0,
            'max_event_inv': 80.0,
            'positions': 2,
            'event_pnl': {'event-a': 4.0},
        },
        'config': {'queue_mult': 1.0},
    }
    path.write_text(json.dumps(payload))

    parsed = rb.parse_replay(path)

    assert parsed['summary']['fills'] == 12
    assert parsed['metrics']['net_pnl'] == 4.0
    assert parsed['metrics']['roi'] == 0.04
    assert parsed['metrics']['max_drawdown_cost'] == 3.0
    assert parsed['metrics']['max_drawdown_mark'] == 12.0
    assert parsed['metrics']['max_drawdown_last_mid'] == 8.0
    assert parsed['metrics']['fresh_book_coverage_avg'] == 0.5
    assert parsed['metrics']['stale_book_cost_max'] == 7.0
    assert parsed['sha256']
    assert 'event_pnl' in parsed['summary']


def test_report_rejects_any_data_violation_even_if_result_says_complete():
    """A row with a data-quality error must never be aggregated as complete."""
    report = rb.aggregate_report(
        run_id='run-bad',
        input_manifest={},
        results=[{
            'scenario': {'name': 'core'},
            'window': {'name': 'latest'},
            'status': 'complete',
            'error': rb.DATA_QUALITY_PREFIX + 'fake violation',
            'metrics': {'net_pnl': 999.0, 'roi': 9.99},
        }])

    assert report['completed'] == 0
    assert report['failed'] == 1
    assert report['best_by_net_pnl'] is None


def test_depth_manifest_requires_zero_records_without_full_l2_provenance():
    """A complete session list cannot excuse rows that lack full L2 levels."""
    import tempfile

    with tempfile.TemporaryDirectory() as raw_tmp:
        tmp_path = Path(raw_tmp)
        depth = tmp_path / 'books_depth.jsonl'
        depth.write_text('{"ts": 100}\n')
        l2 = tmp_path / 'events.jsonl'
        l2.write_text('{"boundary": "start"}\n')
        (tmp_path / 'books_depth.summary.json').write_text(json.dumps({
            'schema': 'poly_weather_l2_depth_tape_summary_v1',
            'rows': 1, 'empty_rows': 0,
            'depth_available': 0, 'depth_missing': 1,
            'depth_top_mismatches': 0, 'missing_conditions': [],
            'l2_events': [str(l2)],
            'replay': {
                'bad_json': 0, 'invalid_events': 0, 'crossed_books': 0,
                'pending_deltas_dropped': 0, 'pending_total_cap_hits': 0,
                'deltas_without_book': 0,
                'manifest': {'coverage_complete': True,
                             'verified_sessions': 1,
                             'clean_sessions': 1},
            },
        }))

        manifest = rb.input_manifest(
            books=depth, gt=tmp_path / 'gt.jsonl',
            trades=tmp_path / 'trades.jsonl',
            universe=tmp_path / 'universe.jsonl',
            current_universe=tmp_path / 'universe_current.json',
            universe_old=tmp_path / 'universe_old.json',
            settled=tmp_path / 'settled.json', depth_books=depth)

    assert manifest['depth_tape']['summary']['depth_available'] == 0
    assert manifest['depth_tape']['complete'] is False


def test_depth_manifest_requires_strict_clean_session(tmp_path):
    touch = tmp_path / 'books.jsonl'
    touch.write_text('{"ts": 100}\n')
    depth = tmp_path / 'books_depth.jsonl'
    depth.write_text('{"ts": 100, "depth_available": true}\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('{"boundary": "start"}\n')
    (tmp_path / 'books_depth.summary.json').write_text(json.dumps({
        'schema': 'poly_weather_l2_depth_tape_summary_v1',
        'books': str(touch), 'l2_events': [str(l2)], 'out': str(depth),
        'rows': 1, 'empty_rows': 0, 'depth_available': 1,
        'depth_missing': 0, 'depth_top_mismatches': 0,
        'replay': {
            'bad_json': 0, 'invalid_events': 0, 'crossed_books': 0,
            'pending_deltas_dropped': 0, 'pending_total_cap_hits': 0,
            'deltas_without_book': 0,
            'manifest': {
                'coverage_complete': True,
                'verified_sessions': 1,
                'clean_sessions': 0,
            },
        },
    }))
    manifest = rb.input_manifest(
        books=touch, gt=tmp_path / 'gt.jsonl',
        trades=tmp_path / 'trades.jsonl',
        universe=tmp_path / 'universe.jsonl',
        current_universe=tmp_path / 'universe_current.json',
        universe_old=tmp_path / 'universe_old.json',
        settled=tmp_path / 'settled.json', depth_books=depth)
    assert manifest['depth_tape']['summary']['l2_strict_clean'] is False
    assert manifest['depth_tape']['complete'] is False


def test_report_aggregates_completed_and_failed_scenarios(tmp_path):
    report = rb.aggregate_report(
        run_id='run-1',
        input_manifest={'books': {'size': 10}},
        results=[
            {
                'scenario': {'name': 'core_080_090_q1'},
                'window': {'name': 'validation'},
                'status': 'complete',
                'metrics': {'net_pnl': 5.0, 'roi': 0.05,
                            'fills': 2, 'settlement_coverage': 1.0},
            },
            {
                'scenario': {'name': 'core_080_090_q3'},
                'window': {'name': 'validation'},
                'status': 'failed',
                'error': 'process exited 2',
                'metrics': {},
            },
        ])

    assert report['schema'] == 'research_backtest_report_v1'
    assert report['status'] == 'partial'
    assert report['completed'] == 1
    assert report['failed'] == 1
    assert report['best_by_net_pnl'] == 'core_080_090_q1'


def test_tape_window_rejects_quotes_after_available_data(tmp_path):
    books = tmp_path / 'books.jsonl'
    books.write_text(json.dumps({'ts': 100}) + '\n' +
                     json.dumps({'ts': 200}) + '\n')
    window = rb.Window(
        name='bad', quote_start='1970-01-01T00:03:00Z',
        quote_end='1970-01-01T00:04:00Z',
        settle_end='1970-01-01T00:05:00Z')

    with pytest.raises(ValueError, match='outside available tape coverage'):
        rb.validate_window(window, tape_start=100, tape_end=200)


def test_no_band_attribution_marks_settled_and_unresolved_legs():
    payload = {
        'fills': [
            {'cond': 'c1', 'leg': 'no', 'price': 0.85, 'size': 10},
            {'cond': 'c1', 'leg': 'no', 'price': 0.65, 'size': 10},
            {'cond': 'c2', 'leg': 'no', 'price': 0.92, 'size': 10},
            {'cond': 'c3', 'leg': 'no', 'price': 0.97, 'size': 10},
            {'cond': 'c1', 'leg': 'yes', 'price': 0.10, 'size': 10},
        ],
        'settled': {
            'c1': {'yes': False, 'no': True},
            'c2': {'yes': True, 'no': False},
        },
    }

    attribution = rb.settlement_band_attribution(payload)

    low = attribution['0.50-0.80']
    assert low['settled_cost'] == 6.5
    assert low['settled_pnl'] == 3.5
    core = attribution['0.80-0.90']
    assert core['settled_cost'] == 8.5
    assert core['settled_pnl'] == 1.5
    assert core['unresolved_cost'] == 0.0
    secondary = attribution['0.90-0.95']
    assert secondary['settled_cost'] == 9.2
    assert secondary['settled_pnl'] == -9.2
    above = attribution['>0.95']
    assert above['unresolved_cost'] == 9.7
    assert attribution['basis'].startswith('NO-leg fill attribution')


def test_resummarize_run_enriches_existing_raw_results(tmp_path):
    run_dir = tmp_path / 'run'
    raw_dir = run_dir / 'raw'
    raw_dir.mkdir(parents=True)
    raw = raw_dir / 'latest__core.json'
    raw.write_text(json.dumps({
        'summary': {'fills': 1, 'buy_cost': 8.5,
                    'realized_total': 1.5,
                    'settlement_coverage': 1.0},
        'settled': {'c1': {'yes': False, 'no': True}},
        'fills': [{'cond': 'c1', 'leg': 'no', 'price': 0.85, 'size': 10}],
    }))
    (run_dir / 'RESULTS.json').write_text(json.dumps({
        'schema': 'research_backtest_report_v1',
        'run_id': 'run',
        'status': 'complete',
        'completed': 1,
        'failed': 0,
        'scenario_count': 1,
        'best_by_net_pnl': 'core',
        'input_manifest': {},
        'results': [{
            'scenario': {'name': 'core'},
            'window': {'name': 'latest'},
            'status': 'complete',
            'metrics': {'net_pnl': 1.5},
            'summary': {},
            'raw_result': 'raw/latest__core.json',
        }],
    }))

    rb.resummarize_run(run_dir)

    report = json.loads((run_dir / 'RESULTS.json').read_text())
    assert report['results'][0]['band_attribution']['0.80-0.90']['settled_pnl'] == 1.5
    assert 'NO-leg settlement attribution' in (run_dir / 'REPORT.md').read_text()


def test_resummarize_run_rejects_incomplete_resolution_sidecar(tmp_path):
    run_dir = tmp_path / 'run'
    raw_dir = run_dir / 'raw'
    raw_dir.mkdir(parents=True)
    raw = raw_dir / 'latest__core.json'
    raw.write_text(json.dumps({
        'summary': {
            'fills': 0, 'buy_cost': 0.0, 'realized_total': 0.0,
            'settlement_coverage': 1.0, 'fresh_book_coverage_avg': 1.0,
            'fresh_book_coverage_min': 1.0, 'server_book_coverage': 1.0,
            'depth_book_coverage': 1.0, 'fills_missing_fee_schedule': 0,
            'fee_paid': 0.0,
        },
        'fills': [],
    }))
    (run_dir / 'RESULTS.json').write_text(json.dumps({
        'schema': 'research_backtest_report_v1',
        'run_id': 'run', 'status': 'complete', 'completed': 1,
        'failed': 0, 'scenario_count': 1, 'best_by_net_pnl': 'core',
        'input_manifest': {
            'resolution_times': {
                'path': 'resolution_times.json', 'complete': False,
                'missing_settled': 46,
            },
        },
        'results': [{
            'scenario': {'name': 'core'}, 'window': {'name': 'latest'},
            'status': 'complete', 'metrics': {'net_pnl': 0.0},
            'summary': {}, 'raw_result': 'raw/latest__core.json',
        }],
    }))

    report = rb.resummarize_run(run_dir)

    assert report['failed'] == 1
    assert report['failures'][0]['error'] == (
        rb.DATA_QUALITY_PREFIX + 'resolution timestamps are incomplete')


def test_resummarize_run_preserves_no_only_protocol_failure(tmp_path):
    run_dir = tmp_path / 'run'
    raw_dir = run_dir / 'raw'
    raw_dir.mkdir(parents=True)
    raw = raw_dir / 'latest__core.json'
    raw.write_text(json.dumps({
        'summary': {'fills': 2, 'buy_cost': 10.0,
                    'realized_total': 1.0,
                    'settlement_coverage': 1.0},
        'settled': {'c1': {'yes': True, 'no': False}},
        'fills': [
            {'cond': 'c1', 'leg': 'yes', 'price': 0.20, 'size': 10, 'ts': 1},
            {'cond': 'c1', 'leg': 'no', 'price': 0.80, 'size': 10, 'ts': 2},
        ],
    }))
    (run_dir / 'RESULTS.json').write_text(json.dumps({
        'schema': 'research_backtest_report_v1',
        'run_id': 'run',
        'status': 'complete',
        'completed': 1,
        'failed': 0,
        'scenario_count': 1,
        'best_by_net_pnl': 'core',
        'input_manifest': {},
        'results': [{
            'scenario': {'name': 'core', 'no_yes_init': True},
            'window': {'name': 'latest'},
            'status': 'complete',
            'metrics': {'net_pnl': 1.0},
            'summary': {},
            'raw_result': 'raw/latest__core.json',
        }],
        'failures': [],
    }))

    report = rb.resummarize_run(run_dir)

    row = report['results'][0]
    assert row['status'] == 'failed'
    assert row['metrics']['fresh_yes_without_prior_no'] == 1
    assert row['error'].startswith('NO-only protocol violation')
    assert report['status'] == 'partial'
    assert report['completed'] == 0
    assert report['failed'] == 1
    assert report['failures'][0]['scenario'] == 'core'
    assert report['failures'][0]['error'] == row['error']


def test_replay_data_quality_gate_rejects_low_fresh_book_coverage():
    metrics = {
        'fresh_yes_without_prior_no': 0,
        'fresh_book_coverage_avg': 0.1168,
        'fresh_book_coverage_min': 0.0,
        'stale_book_cost_max': 793.02,
        'nobook_book_cost_max': 289.81,
    }

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'fresh book coverage' in violation


def test_replay_data_quality_gate_accepts_complete_fresh_books():
    metrics = {
        'fills': 1,
        'fresh_book_coverage_avg': 1.0,
        'fresh_book_coverage_min': 1.0,
        'stale_book_cost_max': 0.0,
        'nobook_book_cost_max': 0.0,
        'fills_missing_quote_age': 0,
        'fills_stale_quote': 0,
        'fill_quote_age_max': 30.0,
        'server_book_coverage': 1.0,
        'depth_book_coverage': 1.0,
        'fills_without_full_depth': 0,
        'fills_missing_depth_provenance': 0,
        'maker_fills_without_full_depth': 0,
        'completion_fills_without_full_depth': 0,
        'fill_depth_sources': {'full_l2': 1},
        'fill_depth_coverage': 1.0,
        'settlement_coverage': 1.0,
        'fills_missing_fee_schedule': 0,
        'fee_paid': 0.18469,
        '_fills': _gate_fill_rows(1),
    }

    assert rb.data_quality_violation(metrics) is None


def test_replay_data_quality_gate_rejects_incomplete_settlement():
    metrics = {
        'fills': 1,
        'fresh_book_coverage_avg': 1.0,
        'fresh_book_coverage_min': 1.0,
        'stale_book_cost_max': 0.0,
        'nobook_book_cost_max': 0.0,
        'fills_missing_quote_age': 0,
        'fills_stale_quote': 0,
        'fill_quote_age_max': 30.0,
        'server_book_coverage': 1.0,
        'depth_book_coverage': 1.0,
        'settlement_coverage': 0.9381381913210248,
    }

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'settlement coverage' in violation


def test_replay_data_quality_gate_rejects_settlement_below_frozen_99pct():
    metrics = {
        'fills': 1,
        'fresh_book_coverage_avg': 1.0,
        'fresh_book_coverage_min': 1.0,
        'stale_book_cost_max': 0.0,
        'nobook_book_cost_max': 0.0,
        'fills_missing_quote_age': 0,
        'fills_stale_quote': 0,
        'fill_quote_age_max': 30.0,
        'server_book_coverage': 1.0,
        'depth_book_coverage': 1.0,
        'settlement_coverage': 0.9899,
    }

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'settlement coverage' in violation


def test_replay_data_quality_gate_accepts_settlement_at_frozen_99pct():
    metrics = {
        'fills': 1,
        'fresh_book_coverage_avg': 1.0,
        'fresh_book_coverage_min': 1.0,
        'stale_book_cost_max': 0.0,
        'nobook_book_cost_max': 0.0,
        'fills_missing_quote_age': 0,
        'fills_stale_quote': 0,
        'fill_quote_age_max': 30.0,
        'server_book_coverage': 1.0,
        'depth_book_coverage': 1.0,
        'fills_without_full_depth': 0,
        'fills_missing_depth_provenance': 0,
        'maker_fills_without_full_depth': 0,
        'completion_fills_without_full_depth': 0,
        'fill_depth_sources': {'full_l2': 1},
        'fill_depth_coverage': 1.0,
        'settlement_coverage': 0.99,
        'fills_missing_fee_schedule': 0,
        'fee_paid': 0.18469,
        '_fills': _gate_fill_rows(1),
    }

    assert rb.data_quality_violation(metrics) is None


@pytest.mark.parametrize('coverage', [None, 'nan', -0.01, 1.01])
def test_replay_data_quality_gate_rejects_invalid_settlement_coverage(coverage):
    metrics = {
        'fills': 1,
        'fresh_book_coverage_avg': 1.0,
        'fresh_book_coverage_min': 1.0,
        'stale_book_cost_max': 0.0,
        'nobook_book_cost_max': 0.0,
        'fills_missing_quote_age': 0,
        'fills_stale_quote': 0,
        'fill_quote_age_max': 30.0,
        'server_book_coverage': 1.0,
        'depth_book_coverage': 1.0,
        'settlement_coverage': coverage,
    }

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'settlement coverage' in violation


def test_replay_data_quality_gate_rejects_a_zero_coverage_interval():
    metrics = {
        'fills': 1,
        'fresh_book_coverage_avg': 0.99,
        'fresh_book_coverage_min': 0.0,
        'stale_book_cost_max': 0.0,
        'nobook_book_cost_max': 0.0,
        'fills_missing_quote_age': 0,
        'fills_stale_quote': 0,
        'fill_quote_age_max': 30.0,
        'server_book_coverage': 1.0,
        'depth_book_coverage': 1.0,
    }

    violation = rb.data_quality_violation(metrics)
    assert violation is not None
    assert 'minimum' in violation


def test_replay_data_quality_gate_rejects_fill_without_quote_provenance():
    metrics = {
        'fills': 1,
        'fresh_book_coverage_avg': 1.0,
        'fresh_book_coverage_min': 1.0,
        'stale_book_cost_max': 0.0,
        'nobook_book_cost_max': 0.0,
        'fills_missing_quote_age': 1,
        'fills_stale_quote': 0,
        'fill_quote_age_max': 30.0,
        'server_book_coverage': 1.0,
        'depth_book_coverage': 1.0,
    }

    violation = rb.data_quality_violation(metrics)
    assert violation is not None
    assert 'quote provenance' in violation


def test_resummarize_data_quality_failure_marks_run_partial(tmp_path):
    run_dir = tmp_path / 'run'
    raw = run_dir / 'raw'
    raw.mkdir(parents=True)
    payload = {
        'summary': {
            'fills': 1,
            'buy_cost': 10.0,
            'total': 1.0,
            'fresh_book_coverage_avg': 0.1,
            'fresh_book_coverage_min': 0.0,
            'stale_book_cost_max': 50.0,
            'nobook_book_cost_max': 10.0,
            'settlement_coverage': 1.0,
            'unresolved_cost': 0.0,
        },
        'fills': [{'cond': 'c', 'leg': 'no', 'ts': 1}],
        'config': {},
    }
    (raw / 'latest__core.json').write_text(json.dumps(payload))
    report = {
        'run_id': 'fixture-run',
        'input_manifest': {},
        'scenario_count': 1,
        'results': [{
            'scenario': {'name': 'core', 'no_yes_init': True},
            'window': {'name': 'latest'},
            'status': 'complete',
            'metrics': {},
            'summary': {},
            'raw_result': 'raw/latest__core.json',
        }],
        'failures': [],
    }
    (run_dir / 'RESULTS.json').write_text(json.dumps(report))

    report = rb.resummarize_run(run_dir)

    row = report['results'][0]
    assert row['status'] == 'failed'
    assert row['error'].startswith('DATA QUALITY violation: fresh book coverage')
    assert report['status'] == 'partial'
    assert report['completed'] == 0
    assert report['failed'] == 1


def test_exploratory_scenarios_are_explicit_and_fixed():
    rows = rb.load_scenarios(rb.EXPLORATORY_SCENARIOS)
    by_name = {row['name']: row for row in rows}

    assert set(by_name) == {'strict_080_089_q3', 'low_050_080_q3'}
    assert by_name['strict_080_089_q3']['max_leg'] == 0.89
    assert by_name['strict_080_089_q3']['queue_mult'] == 3
    assert by_name['low_050_080_q3']['min_leg'] == 0.50
    assert by_name['low_050_080_q3']['max_leg'] == 0.80
    assert by_name['low_050_080_q3']['base_size'] == 100


def test_dual_band_scenario_enables_low_sleeve_in_command(tmp_path):
    scenarios = rb.load_scenarios(rb.DUAL_SCENARIOS)
    scenario = scenarios[0]
    window = rb.Window(
        name='validation', quote_start='2026-10-21T00:00:00Z',
        quote_end='2026-10-28T00:00:00Z',
        settle_end='2026-10-31T00:00:00Z')
    cmd = rb.build_replay_command(
        python='/usr/bin/python3', root=Path('/repo'), scenario=scenario,
        window=window, out=tmp_path / 'result.json',
        books=Path('/repo/books'), gt=Path('/repo/gt'),
        trades=Path('/repo/trades'), universe=Path('/repo/universe'),
        current_universe=Path('/repo/current'),
        universe_old=Path('/repo/old'), settled=Path('/repo/settled'))
    joined = ' '.join(cmd)

    assert '--low-min-leg 0.50' in joined
    assert '--low-max-leg 0.80' in joined
    assert '--low-size 100' in joined
    assert '--low-min-edge 0.02' in joined
    assert '--low-pair-at-cap' in cmd
    assert '--low-no-only' in cmd
    assert '--low-min-edge 0.99' not in joined


def test_fresh_yes_violation_requires_prior_no_fill():
    bad = {'fills': [
        {'cond': 'c1', 'leg': 'yes', 'ts': 1},
        {'cond': 'c1', 'leg': 'no', 'ts': 2},
    ]}
    good = {'fills': [
        {'cond': 'c1', 'leg': 'no', 'ts': 1},
        {'cond': 'c1', 'leg': 'yes', 'ts': 2},
        {'cond': 'c2', 'leg': 'yes', 'ts': 3},
    ]}

    assert rb.fresh_yes_violations(bad) == 1
    assert rb.fresh_yes_violations(good) == 1
    fixed = {'fills': [
        {'cond': 'c2', 'leg': 'no', 'ts': 1},
        {'cond': 'c2', 'leg': 'yes', 'ts': 2},
    ]}
    assert rb.fresh_yes_violations(fixed) == 0


def test_input_manifest_records_exact_resolution_provenance(tmp_path):
    resolution = tmp_path / 'resolution_times.json'
    resolution.write_text(json.dumps({
        'source': 'gamma closedTime',
        'generated': '2026-11-20T20:36:10Z',
        'conditions': 3,
        'resolved': 2,
        'times': {'0xa': 100, '0xb': 200},
        'missing_settled': ['0xc'],
        'scan_errors': [],
    }))
    manifest = rb.input_manifest(
        books=tmp_path / 'books.jsonl', gt=tmp_path / 'gt.jsonl',
        trades=tmp_path / 'trades.jsonl', universe=tmp_path / 'universe.jsonl',
        current_universe=tmp_path / 'universe_current.json',
        universe_old=tmp_path / 'universe_old.json',
        settled=tmp_path / 'settled.json', resolution_times=resolution)

    sidecar = manifest['resolution_times']
    assert sidecar['exists'] is True
    assert sidecar['sha256'] == rb._sha256(resolution)
    assert sidecar['resolved'] == 2
    assert sidecar['missing_settled'] == 1
    assert sidecar['scan_errors'] == 0
    assert manifest['settlement_mode'] == 'exact_resolution_timestamps'
    assert manifest['settlement_missing_timestamps'] == 1


def test_parser_accepts_explicit_depth_tape(tmp_path):
    depth = tmp_path / 'books_depth.jsonl'
    args = rb.parse_args(['--depth-books', str(depth), '--dry-run'])
    assert args.depth_books == str(depth)


def test_dry_run_matrix_uses_depth_tape_as_replay_input(tmp_path, capsys):
    touch = tmp_path / 'books.jsonl'
    touch.write_text(json.dumps({'ts': 100}) + '\n' +
                     json.dumps({'ts': 500}) + '\n')
    depth = tmp_path / 'books_depth.jsonl'
    depth.write_text(json.dumps({
        'ts': 100, 'cond': 'c', 'yes_bid': 0.4, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.6, 'depth_available': False,
    }) + '\n' + json.dumps({
        'ts': 500, 'cond': 'c', 'yes_bid': 0.4, 'yes_ask': 0.45,
        'no_bid': 0.55, 'no_ask': 0.6, 'depth_available': True,
    }) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text('')
    (tmp_path / 'books_depth.summary.json').write_text(json.dumps({
        'schema': 'poly_weather_l2_depth_tape_summary_v1',
        'rows': 2, 'empty_rows': 0, 'depth_available': 1,
        'depth_missing': 1, 'depth_top_mismatches': 0,
        'missing_conditions': [],
        'l2_events': [str(l2)], 'replay': {},
    }))
    for name in ('gt.jsonl', 'trades.jsonl', 'universe.jsonl', 'settled.json'):
        (tmp_path / name).write_text('')
    window = rb.Window(
        name='w', quote_start='1970-01-01T00:02:30Z',
        quote_end='1970-01-01T00:07:00Z',
        settle_end='1970-01-01T00:08:20Z')

    rb.run_matrix(
        scenarios=rb.load_scenarios(rb.DEFAULT_SCENARIOS)[:1],
        windows=[window], out_root=tmp_path / 'runs',
        books=touch, depth_books=depth, gt=tmp_path / 'gt.jsonl',
        trades=tmp_path / 'trades.jsonl',
        universe=tmp_path / 'universe.jsonl',
        current_universe=tmp_path / 'universe_current.json',
        universe_old=tmp_path / 'universe_old.json',
        settled=tmp_path / 'settled.json', dry_run=True)

    commands = [json.loads(line) for line in capsys.readouterr().out.splitlines()
                if line.strip()]
    assert len(commands) == 1
    cmd = commands[0]['command']
    books_arg = cmd[cmd.index('--books-file') + 1]
    assert books_arg == str(depth)


def test_input_manifest_records_depth_tape_and_l2_provenance(tmp_path):
    touch = tmp_path / 'books.jsonl'
    touch.write_text('{"ts": 100}\n')
    depth = tmp_path / 'books_depth.jsonl'
    depth.write_text('{"ts": 100, "depth_available": true}\n')
    l2 = tmp_path / 'events_20261121.jsonl'
    l2.write_text('{"boundary": "start"}\n')
    (tmp_path / 'books_depth.summary.json').write_text(json.dumps({
        'schema': 'poly_weather_l2_depth_tape_summary_v1',
        'books': str(touch),
        'l2_events': [str(l2)],
        'out': str(depth),
        'rows': 1,
        'empty_rows': 0,
        'depth_available': 1,
        'depth_missing': 0,
        'depth_top_mismatches': 0,
        'replay': {
            'bad_json': 0,
            'invalid_events': 0,
            'crossed_books': 0,
            'pending_deltas_dropped': 0,
            'pending_total_cap_hits': 0,
            'deltas_without_book': 0,
            'manifest': {'coverage_complete': True,
                         'verified_sessions': 1,
                         'clean_sessions': 1},
        },
    }))

    manifest = rb.input_manifest(
        books=touch, gt=tmp_path / 'gt.jsonl',
        trades=tmp_path / 'trades.jsonl',
        universe=tmp_path / 'universe.jsonl',
        current_universe=tmp_path / 'universe_current.json',
        universe_old=tmp_path / 'universe_old.json',
        settled=tmp_path / 'settled.json', depth_books=depth)

    assert manifest['books']['path'] == str(depth)
    assert manifest['touch_books']['path'] == str(touch)
    depth_manifest = manifest['depth_tape']
    assert depth_manifest['path'] == str(depth)
    assert depth_manifest['summary']['rows'] == 1
    assert depth_manifest['summary']['depth_available'] == 1
    assert depth_manifest['l2_events'][0]['path'] == str(l2)
    assert depth_manifest['l2_events'][0]['exists'] is True


def test_input_manifest_rejects_incomplete_l2_session_coverage(tmp_path):
    touch = tmp_path / 'books.jsonl'
    touch.write_text('{"ts": 100}\n')
    depth = tmp_path / 'books_depth.jsonl'
    depth.write_text('{"ts": 100, "depth_available": true}\n')
    l2 = tmp_path / 'events_20261121.jsonl'
    l2.write_text('{"boundary": "start"}\n')
    (tmp_path / 'books_depth.summary.json').write_text(json.dumps({
        'schema': 'poly_weather_l2_depth_tape_summary_v1',
        'books': str(touch),
        'l2_events': [str(l2)],
        'out': str(depth),
        'rows': 1,
        'empty_rows': 0,
        'depth_available': 1,
        'depth_missing': 0,
        'depth_top_mismatches': 0,
        'replay': {
            'bad_json': 0,
            'invalid_events': 0,
            'crossed_books': 0,
            'pending_deltas_dropped': 0,
            'pending_total_cap_hits': 0,
            'deltas_without_book': 0,
            'manifest': {'coverage_complete': False},
        },
    }))

    manifest = rb.input_manifest(
        books=touch, gt=tmp_path / 'gt.jsonl',
        trades=tmp_path / 'trades.jsonl',
        universe=tmp_path / 'universe.jsonl',
        current_universe=tmp_path / 'universe_current.json',
        universe_old=tmp_path / 'universe_old.json',
        settled=tmp_path / 'settled.json', depth_books=depth)

    assert manifest['depth_tape']['complete'] is False
    assert manifest['depth_tape']['summary']['l2_coverage_complete'] is False


def test_run_matrix_rejects_incomplete_l2_depth_manifest(tmp_path, monkeypatch):
    touch = tmp_path / 'books.jsonl'
    touch.write_text(json.dumps({'ts': 100}) + '\n')
    depth = tmp_path / 'books_depth.jsonl'
    depth.write_text(json.dumps({'ts': 100, 'depth_available': True}) + '\n')
    l2 = tmp_path / 'events.jsonl'
    l2.write_text(json.dumps({'boundary': 'start'}) + '\n')
    (tmp_path / 'books_depth.summary.json').write_text(json.dumps({
        'schema': 'poly_weather_l2_depth_tape_summary_v1',
        'books': str(touch), 'l2_events': [str(l2)], 'out': str(depth),
        'rows': 1, 'empty_rows': 0, 'depth_available': 1,
        'depth_missing': 0, 'depth_top_mismatches': 0,
        'replay': {
            'bad_json': 0, 'invalid_events': 0, 'crossed_books': 0,
            'pending_deltas_dropped': 0, 'pending_total_cap_hits': 0,
            'deltas_without_book': 0,
            'manifest': {'coverage_complete': False},
        },
    }))
    gt = tmp_path / 'gt.jsonl'; gt.write_text('')
    trades = tmp_path / 'trades.jsonl'; trades.write_text('')
    universe = tmp_path / 'universe.jsonl'; universe.write_text('')
    settled = tmp_path / 'settled.json'; settled.write_text('{}')
    raw = {
        'summary': {
            'fills': 0, 'buy_cost': 0.0, 'realized_total': 0.0,
            'settlement_coverage': 1.0, 'fresh_book_coverage_avg': 1.0,
            'fresh_book_coverage_min': 1.0, 'server_book_coverage': 1.0,
            'depth_book_coverage': 1.0, 'fills_missing_fee_schedule': 0,
            'fee_paid': 0.0,
        },
        'fills': [],
    }
    def fake_run(cmd, **kwargs):
        out = Path(cmd[cmd.index('--out') + 1])
        out.write_text(json.dumps(raw))
        class Result:
            returncode = 0
            stdout = ''
            stderr = ''
        return Result()
    monkeypatch.setattr(rb.subprocess, 'run', fake_run)
    monkeypatch.setattr(rb, 'read_jsonl_bounds', lambda _p: (0, 10_000))
    monkeypatch.setattr(rb, 'validate_window', lambda *_a, **_k: None)
    window = rb.Window(
        name='w', quote_start='1970-01-01T00:00:00Z',
        quote_end='1970-01-01T00:01:40Z',
        settle_end='1970-01-01T00:03:20Z')
    _run, report = rb.run_matrix(
        scenarios=[dict(rb.DEFAULT_SCENARIOS[0], name='s')],
        windows=[window], out_root=tmp_path / 'runs',
        books=touch, gt=gt, trades=trades, universe=universe,
        current_universe=universe, universe_old=universe,
        settled=settled, depth_books=depth, allow_failed=True)
    assert report['failed'] == 1
    assert report['failures'][0]['error'] == (
        rb.DATA_QUALITY_PREFIX + 'L2 session/depth coverage is incomplete')


def test_run_matrix_rejects_incomplete_resolution_manifest(tmp_path, monkeypatch):
    touch = tmp_path / 'books.jsonl'; touch.write_text(json.dumps({'ts': 100}) + '\n')
    gt = tmp_path / 'gt.jsonl'; gt.write_text('')
    trades = tmp_path / 'trades.jsonl'; trades.write_text('')
    universe = tmp_path / 'universe.jsonl'; universe.write_text('')
    settled = tmp_path / 'settled.json'; settled.write_text('{}')
    resolution = tmp_path / 'resolution_times.json'
    resolution.write_text(json.dumps({
        'source': 'gamma closedTime', 'generated': '2026-01-01T00:00:00Z',
        'conditions': 2, 'resolved': 1, 'times': {'0xa': 100},
        'missing_settled': ['0xb'], 'scan_errors': [],
    }))
    raw = {
        'summary': {
            'fills': 0, 'buy_cost': 0.0, 'realized_total': 0.0,
            'settlement_coverage': 1.0, 'fresh_book_coverage_avg': 1.0,
            'fresh_book_coverage_min': 1.0, 'server_book_coverage': 1.0,
            'depth_book_coverage': 1.0, 'fills_missing_fee_schedule': 0,
            'fee_paid': 0.0,
        },
        'fills': [],
    }
    def fake_run(cmd, **kwargs):
        Path(cmd[cmd.index('--out') + 1]).write_text(json.dumps(raw))
        class Result:
            returncode = 0; stdout = ''; stderr = ''
        return Result()
    monkeypatch.setattr(rb.subprocess, 'run', fake_run)
    monkeypatch.setattr(rb, 'read_jsonl_bounds', lambda _p: (0, 10_000))
    monkeypatch.setattr(rb, 'validate_window', lambda *_a, **_k: None)
    window = rb.Window(
        name='w', quote_start='1970-01-01T00:00:00Z',
        quote_end='1970-01-01T00:01:40Z',
        settle_end='1970-01-01T00:03:20Z')
    _run, report = rb.run_matrix(
        scenarios=[dict(rb.DEFAULT_SCENARIOS[0], name='s')],
        windows=[window], out_root=tmp_path / 'runs',
        books=touch, gt=gt, trades=trades, universe=universe,
        current_universe=universe, universe_old=universe,
        settled=settled, resolution_times=resolution, allow_failed=True)
    assert report['failed'] == 1
    assert report['failures'][0]['error'] == (
        rb.DATA_QUALITY_PREFIX + 'resolution timestamps are incomplete')


def test_input_manifest_rejects_missing_depth_summary(tmp_path):
    touch = tmp_path / 'books.jsonl'
    touch.write_text('{"ts": 100}\n')
    depth = tmp_path / 'books_depth.jsonl'
    depth.write_text('{"ts": 100, "depth_available": false}\n')

    with pytest.raises(ValueError, match='depth summary'):
        rb.input_manifest(
            books=touch, gt=tmp_path / 'gt.jsonl',
            trades=tmp_path / 'trades.jsonl',
            universe=tmp_path / 'universe.jsonl',
            current_universe=tmp_path / 'universe_current.json',
            universe_old=tmp_path / 'universe_old.json',
            settled=tmp_path / 'settled.json', depth_books=depth)


def test_replay_data_quality_gate_rejects_missing_server_book_provenance():
    metrics = {
        'fills': 1,
        'fresh_book_coverage_avg': 1.0,
        'fresh_book_coverage_min': 1.0,
        'stale_book_cost_max': 0.0,
        'nobook_book_cost_max': 0.0,
        'fills_missing_quote_age': 0,
        'fills_stale_quote': 0,
        'fill_quote_age_max': 30.0,
        'server_book_coverage': 0.0,
        'depth_book_coverage': 1.0,
    }
    violation = rb.data_quality_violation(metrics)
    assert violation is not None
    assert 'server book provenance' in violation


def test_replay_data_quality_gate_rejects_missing_full_depth():
    metrics = {
        'fills': 1,
        'fresh_book_coverage_avg': 1.0,
        'fresh_book_coverage_min': 1.0,
        'stale_book_cost_max': 0.0,
        'nobook_book_cost_max': 0.0,
        'fills_missing_quote_age': 0,
        'fills_stale_quote': 0,
        'fill_quote_age_max': 30.0,
        'server_book_coverage': 1.0,
        'depth_book_coverage': 0.0,
    }
    violation = rb.data_quality_violation(metrics)
    assert violation is not None
    assert 'depth coverage' in violation


def _gate_fill_rows(count=2):
    """Minimal retained rows for tests focused on other gate dimensions."""
    schedule = {'rate': 0.01, 'exponent': 1,
                'takerOnly': True, 'rebateRate': 0.25}
    rows = []
    for index in range(count):
        leg = 'no' if index % 2 == 0 else 'yes'
        rows.append({
            'cond': f'c{index}', 'leg': leg, 'cause': 'maker',
            'price': 0.50, 'size': 1.0, 'depth_ahead_shares': 0.0,
            'fee': 0.0, 'fee_source': 'maker_zero_by_protocol',
            'fee_schedule': schedule,
            **_full_fill_depth_identity(leg=leg),
        })
    return rows


def _gate_metrics_with_full_fill_depth():
    return {
        'fills': 2,
        'fresh_book_coverage_avg': 1.0,
        'fresh_book_coverage_min': 1.0,
        'stale_book_cost_max': 0.0,
        'nobook_book_cost_max': 0.0,
        'fills_missing_quote_age': 0,
        'fills_stale_quote': 0,
        'fill_quote_age_max': 30.0,
        'server_book_coverage': 1.0,
        'depth_book_coverage': 1.0,
        'fills_without_full_depth': 0,
        'fills_missing_depth_provenance': 0,
        'maker_fills_without_full_depth': 0,
        'completion_fills_without_full_depth': 0,
        'fill_depth_sources': {'full_l2': 2},
        'fill_depth_coverage': 1.0,
        'settlement_coverage': 1.0,
        'fills_missing_fee_schedule': 0,
        'fee_paid': 0.18469,
        '_fills': _gate_fill_rows(2),
    }


def _full_fill_depth_identity(*, leg='no'):
    return {
        'own_order_lifecycle_verified': True,
        'depth_available': True,
        'depth_source': 'full_l2',
        'depth_fallback_reason': None,
        'depth_book_hash': 'n' * 40 if leg == 'no' else 'y' * 40,
        'depth_book_ts_ms': (1_700_000_001_000 if leg == 'no'
                             else 1_700_000_000_000),
        'depth_yes_book_hash': 'y' * 40,
        'depth_no_book_hash': 'n' * 40,
        'depth_yes_book_ts_ms': 1_700_000_000_000,
        'depth_no_book_ts_ms': 1_700_000_001_000,
        'depth_session_ids': ['session-1', 'session-1'],
        'depth_last_update_ts_ms': 1_700_000_001_000,
        'depth_last_applied_server_ts_ms': 1_700_000_001_000,
        'depth_last_received_ts': 1_700_000_002.0,
        'depth_last_applied_received_ts': 1_700_000_002.0,
        'depth_causal_complete': True,
        'depth_synthetic': False,
        'yes_depth_synthetic': False,
        'no_depth_synthetic': False,
    }


def test_replay_gate_rejects_fills_without_retained_fill_rows():
    """Summary counters alone cannot prove per-fill fee/depth provenance."""
    metrics = _gate_metrics_with_full_fill_depth()
    metrics.pop('_fills', None)

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'retained fill rows' in violation


def test_replay_data_quality_gate_rejects_any_fill_without_full_depth():
    metrics = _gate_metrics_with_full_fill_depth()
    metrics.update({
        'fills_without_full_depth': 1,
        'maker_fills_without_full_depth': 1,
        'fill_depth_coverage': 0.5,
    })

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'fill depth provenance' in violation


def test_replay_data_quality_gate_rejects_missing_fee_provenance():
    metrics = _gate_metrics_with_full_fill_depth()
    metrics.pop('fills_missing_fee_schedule', None)

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'fee provenance' in violation


def test_replay_data_quality_gate_rejects_any_fill_without_fee_schedule():
    metrics = _gate_metrics_with_full_fill_depth()
    metrics.update({
        'fills_missing_fee_schedule': 1,
        'fee_paid': 0.0,
    })

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'fee provenance' in violation


def test_replay_data_quality_gate_requires_fill_level_depth_metrics():
    metrics = _gate_metrics_with_full_fill_depth()
    for key in ('fills_without_full_depth', 'fills_missing_depth_provenance',
                'maker_fills_without_full_depth',
                'completion_fills_without_full_depth',
                'fill_depth_coverage'):
        metrics.pop(key)

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'fill depth provenance' in violation


def test_replay_data_quality_gate_requires_fill_depth_source_counts():
    metrics = _gate_metrics_with_full_fill_depth()
    metrics.pop('fill_depth_sources')

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'fill depth source' in violation


def test_parse_replay_rejects_touch_fallback_even_when_summary_claims_full_depth(tmp_path):
    summary = _gate_metrics_with_full_fill_depth()
    summary.update({
        'fills': 1,
        'buy_cost': 10.0,
        'realized_total': 0.0,
        'unresolved_cost': 0.0,
        'max_inv': 10.0,
        'max_event_inv': 10.0,
        'event_pnl': {},
        'positions': 1,
        'fill_depth_sources': {'full_l2': 1},
    })
    payload = {
        'summary': summary,
        'fills': [{
            'cond': 'c', 'leg': 'no', 'cause': 'maker',
            'price': 0.50, 'size': 10.0,
                'fee': 0.0, 'fee_schedule': {
                    'rate': 0.05, 'exponent': 1,
                    'takerOnly': True, 'rebateRate': 0.25,
                }, 'fee_source': 'maker_zero_by_protocol',
            'depth_available': False,
            'depth_source': 'touch_size_fallback',
            'depth_fallback_reason': 'bid_levels_missing',
        }],
    }
    path = tmp_path / 'replay.json'
    path.write_text(json.dumps(payload))

    parsed = rb.parse_replay(path)
    violation = rb.data_quality_violation(parsed['metrics'])

    assert violation is not None
    assert 'per-fill depth evidence' in violation


def test_parse_replay_rejects_full_depth_without_snapshot_identity(tmp_path):
    summary = _gate_metrics_with_full_fill_depth()
    summary.update({
        'fills': 1,
        'buy_cost': 10.0,
        'realized_total': 0.0,
        'unresolved_cost': 0.0,
        'max_inv': 10.0,
        'max_event_inv': 10.0,
        'event_pnl': {},
        'positions': 1,
        'fill_depth_sources': {'full_l2': 1},
    })
    payload = {
        'summary': summary,
        'fills': [{
            'cond': 'c', 'leg': 'no', 'cause': 'maker',
            'price': 0.50, 'size': 10.0,
                'fee': 0.0, 'fee_schedule': {
                    'rate': 0.05, 'exponent': 1,
                    'takerOnly': True, 'rebateRate': 0.25,
                }, 'fee_source': 'maker_zero_by_protocol',
            'depth_available': True,
            'depth_source': 'full_l2',
            'depth_fallback_reason': None,
            'depth_ahead_shares': 0.0,
        }],
    }
    path = tmp_path / 'replay.json'
    path.write_text(json.dumps(payload))

    parsed = rb.parse_replay(path)
    violation = rb.data_quality_violation(parsed['metrics'])

    assert violation is not None
    assert 'per-fill depth evidence' in violation
    assert 'snapshot' in violation


def test_parse_replay_rejects_full_depth_without_session_identity(tmp_path):
    summary = _gate_metrics_with_full_fill_depth()
    summary.update({
        'fills': 1,
        'buy_cost': 10.0,
        'realized_total': 0.0,
        'unresolved_cost': 0.0,
        'max_inv': 10.0,
        'max_event_inv': 10.0,
        'event_pnl': {},
        'positions': 1,
        'fill_depth_sources': {'full_l2': 1},
    })
    fill = {
        'cond': 'c', 'leg': 'no', 'cause': 'maker',
        'price': 0.50, 'size': 10.0, 'depth_ahead_shares': 2.0,
        'fee': 0.0, 'fee_source': 'maker_zero_by_protocol',
        'fee_schedule': {'rate': 0.05, 'exponent': 1,
                         'takerOnly': True, 'rebateRate': 0.25},
        **_full_fill_depth_identity(),
    }
    fill.pop('depth_session_ids')
    path = tmp_path / 'replay.json'
    path.write_text(json.dumps({'summary': summary, 'fills': [fill]}))

    parsed = rb.parse_replay(path)
    violation = rb.data_quality_violation(parsed['metrics'])

    assert violation is not None
    assert 'session' in violation


def test_parse_replay_accepts_fully_provenanced_maker_and_completion_fills(tmp_path):
    summary = _gate_metrics_with_full_fill_depth()
    summary.update({
        'buy_cost': 17.25,
        'realized_total': 0.75,
        'unresolved_cost': 0.0,
        'max_inv': 17.25,
        'max_event_inv': 17.25,
        'event_pnl': {'event-a': 0.75},
        'positions': 1,
    })
    schedule = {
        'rate': 0.05, 'exponent': 1,
        'takerOnly': True, 'rebateRate': 0.25,
    }
    maker = {
        'cond': 'c1', 'leg': 'no', 'cause': 'maker',
        'price': 0.50, 'size': 10.0, 'depth_ahead_shares': 2.0,
        'ts': 1_700_000_002.0,
        'fee': 0.0, 'fee_source': 'maker_zero_by_protocol',
        'fee_schedule': schedule,
        **_full_fill_depth_identity(leg='no'),
    }
    completion = {
        'cond': 'c1', 'leg': 'yes', 'cause': 'completion',
        'price': 0.45, 'size': 15.0,
        'ts': 1_700_000_002.0,
        'levels_used': [
            {'price': '0.40', 'size': '5'},
            {'price': '0.475', 'size': '10'},
        ],
        'depth_levels_used': 2,
        'depth_available_qty': 15.0,
        'fee': 0.18469, 'fee_source': 'point_in_time_universe',
        'fee_schedule': schedule,
        **_full_fill_depth_identity(leg='yes'),
    }
    path = tmp_path / 'replay.json'
    path.write_text(json.dumps({
        'summary': summary,
        'fills': [maker, completion],
        'config': {'queue_mult': 1.0},
    }))

    parsed = rb.parse_replay(path)

    assert rb.per_fill_depth_evidence_violation(summary, [maker, completion]) is None
    assert rb.data_quality_violation(parsed['metrics']) is None


def test_parse_replay_rejects_maker_fill_without_causal_snapshot_flag(tmp_path):
    """A full-depth fill still cannot pass when its timing proof is false."""
    summary = _gate_metrics_with_full_fill_depth()
    summary.update({
        'fills': 1, 'buy_cost': 10.0, 'realized_total': 0.0,
        'unresolved_cost': 0.0, 'max_inv': 10.0, 'max_event_inv': 10.0,
        'event_pnl': {}, 'positions': 1, 'fill_depth_sources': {'full_l2': 1},
    })
    fill = {
        'cond': 'c', 'leg': 'no', 'cause': 'maker',
        'price': 0.50, 'size': 10.0, 'depth_ahead_shares': 2.0,
        'ts': 1_700_000_002.0,
        'fee': 0.0, 'fee_source': 'maker_zero_by_protocol',
        'fee_schedule': {'rate': 0.05, 'exponent': 1,
                         'takerOnly': True, 'rebateRate': 0.25},
        **_full_fill_depth_identity(leg='no'),
    }
    fill['depth_causal_complete'] = False
    path = tmp_path / 'replay.json'
    path.write_text(json.dumps({'summary': summary, 'fills': [fill]}))

    parsed = rb.parse_replay(path)
    violation = rb.data_quality_violation(parsed['metrics'])

    assert violation is not None
    assert 'causal timing' in violation


def test_parse_replay_blocks_maker_without_authenticated_own_order_lifecycle(tmp_path):
    """Full public depth cannot substitute for an authenticated maker fill."""
    summary = _gate_metrics_with_full_fill_depth()
    summary.update({
        'fills': 1,
        'buy_cost': 10.0,
        'realized_total': 0.0,
        'unresolved_cost': 0.0,
        'max_inv': 10.0,
        'max_event_inv': 10.0,
        'event_pnl': {},
        'positions': 1,
        'fill_depth_sources': {'full_l2': 1},
    })
    fill = {
        'cond': 'c', 'leg': 'no', 'cause': 'maker',
        'price': 0.50, 'size': 10.0, 'depth_ahead_shares': 2.0,
        'ts': 1_700_000_002.0,
        'fee': 0.0, 'fee_source': 'maker_zero_by_protocol',
        'fee_schedule': {'rate': 0.05, 'exponent': 1,
                         'takerOnly': True, 'rebateRate': 0.25},
        **_full_fill_depth_identity(leg='no'),
    }
    fill['own_order_lifecycle_verified'] = False
    path = tmp_path / 'replay.json'
    path.write_text(json.dumps({'summary': summary, 'fills': [fill]}))

    parsed = rb.parse_replay(path)
    violation = rb.data_quality_violation(parsed['metrics'])

    assert violation is not None
    assert 'own-order lifecycle unavailable' in violation


def test_parse_replay_rejects_depth_snapshot_after_fill(tmp_path):
    summary = _gate_metrics_with_full_fill_depth()
    summary.update({
        'fills': 1,
        'buy_cost': 10.0,
        'realized_total': 0.0,
        'unresolved_cost': 0.0,
        'max_inv': 10.0,
        'max_event_inv': 10.0,
        'event_pnl': {},
        'positions': 1,
        'fill_depth_sources': {'full_l2': 1},
    })
    fill = {
        'cond': 'c', 'leg': 'no', 'cause': 'maker',
        'price': 0.50, 'size': 10.0, 'depth_ahead_shares': 2.0,
        'ts': 1_699_999_999.0,
        'fee': 0.0, 'fee_source': 'maker_zero_by_protocol',
        'fee_schedule': {'rate': 0.05, 'exponent': 1,
                         'takerOnly': True, 'rebateRate': 0.25},
        **_full_fill_depth_identity(leg='no'),
    }
    path = tmp_path / 'replay.json'
    path.write_text(json.dumps({'summary': summary, 'fills': [fill]}))

    parsed = rb.parse_replay(path)
    violation = rb.data_quality_violation(parsed['metrics'])

    assert violation is not None
    assert 'postdates the fill' in violation


def test_parse_replay_rejects_synthetic_full_depth_fill(tmp_path):
    summary = _gate_metrics_with_full_fill_depth()
    summary.update({
        'fills': 1, 'buy_cost': 10.0, 'realized_total': 0.0,
        'unresolved_cost': 0.0, 'max_inv': 10.0, 'max_event_inv': 10.0,
        'event_pnl': {}, 'positions': 1, 'fill_depth_sources': {'full_l2': 1},
    })
    fill = {
        'cond': 'c', 'leg': 'no', 'cause': 'maker',
        'price': 0.50, 'size': 10.0, 'depth_ahead_shares': 2.0,
        'ts': 1_700_000_002.0,
        'fee': 0.0, 'fee_source': 'maker_zero_by_protocol',
        'fee_schedule': {'rate': 0.05, 'exponent': 1,
                         'takerOnly': True, 'rebateRate': 0.25},
        **_full_fill_depth_identity(leg='no'),
        'depth_synthetic': True,
        'yes_depth_synthetic': False,
        'no_depth_synthetic': True,
    }
    path = tmp_path / 'replay.json'
    path.write_text(json.dumps({'summary': summary, 'fills': [fill]}))

    parsed = rb.parse_replay(path)
    violation = rb.data_quality_violation(parsed['metrics'])

    assert violation is not None
    assert 'synthetic' in violation


def test_parse_replay_rejects_fill_using_other_session_snapshot(tmp_path):
    summary = _gate_metrics_with_full_fill_depth()
    summary.update({
        'fills': 1,
        'buy_cost': 10.0,
        'realized_total': 0.0,
        'unresolved_cost': 0.0,
        'max_inv': 10.0,
        'max_event_inv': 10.0,
        'event_pnl': {},
        'positions': 1,
        'fill_depth_sources': {'full_l2': 1},
    })
    fill = {
        'cond': 'c', 'leg': 'no', 'cause': 'maker',
        'price': 0.50, 'size': 10.0, 'depth_ahead_shares': 2.0,
        'fee': 0.0, 'fee_source': 'maker_zero_by_protocol',
        'fee_schedule': {'rate': 0.05, 'exponent': 1,
                         'takerOnly': True, 'rebateRate': 0.25},
        **_full_fill_depth_identity(leg='no'),
    }
    fill['depth_session_ids'] = ['session-1', 'session-2']
    path = tmp_path / 'replay.json'
    path.write_text(json.dumps({'summary': summary, 'fills': [fill]}))

    parsed = rb.parse_replay(path)
    violation = rb.data_quality_violation(parsed['metrics'])

    assert violation is not None
    assert 'session' in violation


def test_parse_replay_rejects_leg_specific_book_identity_mismatch(tmp_path):
    summary = _gate_metrics_with_full_fill_depth()
    summary.update({
        'fills': 1,
        'buy_cost': 10.0,
        'realized_total': 0.0,
        'unresolved_cost': 0.0,
        'max_inv': 10.0,
        'max_event_inv': 10.0,
        'event_pnl': {},
        'positions': 1,
        'fill_depth_sources': {'full_l2': 1},
    })
    fill = {
        'cond': 'c', 'leg': 'no', 'cause': 'maker',
        'price': 0.50, 'size': 10.0, 'depth_ahead_shares': 2.0,
        'ts': 1_700_000_002.0,
        'fee': 0.0, 'fee_source': 'maker_zero_by_protocol',
        'fee_schedule': {'rate': 0.05, 'exponent': 1,
                         'takerOnly': True, 'rebateRate': 0.25},
        **_full_fill_depth_identity(leg='no'),
    }
    fill['depth_book_hash'] = 'y' * 40
    path = tmp_path / 'replay.json'
    path.write_text(json.dumps({'summary': summary, 'fills': [fill]}))

    parsed = rb.parse_replay(path)
    violation = rb.data_quality_violation(parsed['metrics'])

    assert violation is not None
    assert 'leg book identity' in violation


def test_replay_gate_rejects_fill_depth_source_count_mismatch():
    metrics = _gate_metrics_with_full_fill_depth()
    metrics['fill_depth_sources'] = {
        'full_l2': 0,
        'touch_size_fallback': 2,
    }

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'fill depth source' in violation


def test_replay_gate_rejects_nonzero_fallback_count_without_total():
    metrics = _gate_metrics_with_full_fill_depth()
    metrics['maker_fills_without_full_depth'] = 1

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'fill depth provenance' in violation


def test_replay_data_quality_gate_requires_100pct_fill_depth():
    metrics = _gate_metrics_with_full_fill_depth()
    metrics['fill_depth_coverage'] = 0.999

    violation = rb.data_quality_violation(metrics)

    assert violation is not None
    assert 'fill depth coverage' in violation


def test_fee_evidence_recomputes_completion_fee_from_levels():
    schedule = {
        'rate': 0.05, 'exponent': 1,
        'takerOnly': True, 'rebateRate': 0.25,
    }
    fill = {
        'cause': 'completion', 'leg': 'yes', 'price': 0.45, 'size': 15.0,
        'levels_used': [
            {'price': '0.40', 'size': '5'},
            {'price': '0.475', 'size': '10'},
        ],
        'fee': 0.18469,
        'fee_schedule': schedule,
        'fee_source': 'point_in_time_universe',
    }
    assert rb.per_fill_fee_evidence_violation([fill]) is None
    fill['fee'] = 0.0
    violation = rb.per_fill_fee_evidence_violation([fill])
    assert violation is not None
    assert 'recompute' in violation


def test_parse_args_accepts_windows_file():
    args = rb.parse_args(['--windows-file', '/tmp/windows.json'])
    assert args.windows_file == '/tmp/windows.json'


def test_main_uses_windows_file_for_selection(monkeypatch):
    seen = {}

    def fake_run_matrix(**kwargs):
        seen['windows'] = kwargs['windows']
        return '/tmp/run', {'status': 'dry_run', 'results': []}

    monkeypatch.setattr(rb, 'run_matrix', fake_run_matrix)
    import json
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / 'windows.json'
        p.write_text(json.dumps([{
            'name': 'd45', 'quote_start': '2026-11-21T23:24:50Z',
            'quote_end': '2026-11-21T23:54:00Z',
            'settle_end': '2026-11-21T23:54:10Z'}]))
        rc = rb.main(['--windows-file', str(p), '--window', 'd45',
                      '--dry-run'])
    assert rc == 0
    assert [w.name for w in seen['windows']] == ['d45']



def test_default_family_and_scenarios_match_frozen_v4_only():
    assert rb.DEFAULT_FAMILY == 'highest'
    scenarios = rb.load_scenarios(rb.DEFAULT_SCENARIOS)
    assert scenarios
    for scenario in scenarios:
        assert scenario['min_hours'] == 3
        assert scenario['max_hours'] == 12
        assert scenario['min_leg'] >= 0.50
        assert scenario['max_leg'] <= 0.95
