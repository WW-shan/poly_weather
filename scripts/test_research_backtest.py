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
        settled=Path('/repo/settled'))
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
