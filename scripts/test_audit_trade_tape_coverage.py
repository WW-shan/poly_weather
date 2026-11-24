#!/usr/bin/env python3
"""Regression tests for authoritative trade-tape coverage auditing."""
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_trade_tape_coverage as audit


A = '0x' + 'a' * 64
B = '0x' + 'b' * 64


def _write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(row, sort_keys=True) + '\n' for row in rows))


def _market_receipt(*, run_id, cycle, cond, cutoff, fetched, status='complete', **extra):
    return dict(
        schema='poly_weather.gt_market_coverage_v1',
        run_id=run_id,
        cycle=cycle,
        condition_id=cond,
        status=status,
        cutoff_epoch=cutoff,
        fetched_at_epoch=fetched,
        role_complete=extra.pop('role_complete', True),
        taker_prints=extra.pop('taker_prints', 0),
        maker_prints=extra.pop('maker_prints', 0),
        unclassified_prints=extra.pop('unclassified_prints', 0),
        **extra,
    )


def _cycle_receipt(*, run_id, cycle, cutoff, finished, complete=True,
                   planned=2, completed=2, errors=0, **extra):
    return dict(
        schema='poly_weather.gt_cycle_coverage_v1',
        run_id=run_id,
        cycle=cycle,
        cutoff_epoch=cutoff,
        finished_at_epoch=finished,
        complete=complete,
        status='complete' if complete else 'incomplete',
        markets_planned=planned,
        markets_complete=completed,
        errors=errors,
        **extra,
    )


def _canonical_sha(rows):
    raw = json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(raw).hexdigest()


def _trade(*, ts, ingest, cond, wallet='0x' + '1' * 40, price=0.5, size=10):
    return dict(
        ts=ts,
        ingest_ts=ingest,
        cond=cond,
        asset='token-' + cond[-4:],
        price=price,
        size=size,
        side='BUY',
        wallet=wallet,
        transactionHash='0x' + f'{ts:064x}',
    )


def test_audit_uses_latest_valid_cycle_and_per_market_fetch_times(tmp_path):
    coverage = tmp_path / 'coverage.jsonl'
    universe = tmp_path / 'universe.json'
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'

    universe.write_text(json.dumps([{'conditionId': A}, {'conditionId': B}]))
    _write_jsonl(coverage, [
        _cycle_receipt(run_id='old', cycle=1, cutoff=10, finished=50),
        _market_receipt(run_id='old', cycle=1, cond=A, cutoff=10, fetched=40),
        _market_receipt(run_id='old', cycle=1, cond=B, cutoff=10, fetched=45),

        _cycle_receipt(run_id='current', cycle=2, cutoff=100, finished=300),
        _market_receipt(run_id='current', cycle=2, cond=A, cutoff=100, fetched=200),
        _market_receipt(run_id='current', cycle=2, cond=B, cutoff=100, fetched=220),

        # A newer cutoff from an unfinished cycle must never exclude rows that
        # the latest complete cycle was required to cover.
        _cycle_receipt(run_id='current', cycle=3, cutoff=500, finished=350,
                       complete=False, completed=1, errors=1),
        _market_receipt(run_id='current', cycle=3, cond=A, cutoff=500, fetched=600),
    ])

    b_present = dict(
        _trade(ts=150, ingest=210, cond=B, price=0.430),
        marketRole='maker',
        marketRoleSource='api_taker_only_comparison',
    )
    a_missing = _trade(ts=120, ingest=190, cond=A, price=0.43)
    a_too_late_for_receipt = _trade(ts=130, ingest=230, cond=A, price=0.43)
    _write_jsonl(gt, [b_present])
    _write_jsonl(trades, [a_missing, b_present, a_too_late_for_receipt])

    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        trades_path=trades,
        universe_path=universe,
    )

    assert result['selected_cycle']['run_id'] == 'current'
    assert result['selected_cycle']['cycle'] == 2
    assert result['selected_cycle']['cutoff_epoch'] == 100
    assert result['coverage']['realtime_expected_rows'] == 2
    assert result['coverage']['matched_realtime_rows'] == 1
    assert result['coverage']['missing_now'] == 1
    assert result['coverage']['pending_after_fetch'] == 1
    assert result['missing_samples'][0]['ts'] == 120
    assert result['status'] == 'FAIL'


def test_audit_uses_latest_valid_cycle_that_matches_requested_universe(tmp_path):
    coverage = tmp_path / 'coverage.jsonl'
    universe = tmp_path / 'universe.json'
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'

    universe.write_text(json.dumps([{'conditionId': A}, {'conditionId': B}]))
    _write_jsonl(coverage, [
        _cycle_receipt(run_id='exact', cycle=1, cutoff=100, finished=200,
                       window_end_epoch=100),
        _market_receipt(run_id='exact', cycle=1, cond=A, cutoff=100,
                        fetched=150),
        _market_receipt(run_id='exact', cycle=1, cond=B, cutoff=100,
                        fetched=160),

        # A later complete cycle over a narrowed universe must not mask the
        # earlier exact baseline for the requested frozen universe.
        _cycle_receipt(run_id='narrow', cycle=2, cutoff=300, finished=400,
                       planned=1, completed=1),
        _market_receipt(run_id='narrow', cycle=2, cond=A, cutoff=300,
                        fetched=350),
    ])
    _write_jsonl(gt, [])
    _write_jsonl(trades, [])

    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        trades_path=trades,
        universe_path=universe,
    )

    assert result['status'] == 'PASS'
    assert result['selected_cycle']['run_id'] == 'exact'
    assert result['selected_cycle']['cycle'] == 1
    assert result['checks']['selected_cycle_matches_current_universe'] is True


def test_audit_fails_closed_when_complete_cycle_does_not_cover_universe(tmp_path):
    coverage = tmp_path / 'coverage.jsonl'
    universe = tmp_path / 'universe.json'
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'

    universe.write_text(json.dumps([{'conditionId': A}, {'conditionId': B}]))
    _write_jsonl(coverage, [
        _cycle_receipt(run_id='current', cycle=1, cutoff=100, finished=300),
        _market_receipt(run_id='current', cycle=1, cond=A, cutoff=100, fetched=200),
    ])
    _write_jsonl(gt, [])
    _write_jsonl(trades, [])

    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        trades_path=trades,
        universe_path=universe,
    )

    assert result['status'] == 'INCOMPLETE'
    assert result['selected_cycle'] is None
    assert result['checks']['receipt_universe_exact'] is False
    assert result['universe']['missing_conditions'] == [B]
    assert result['latest_summary']['cycle'] == 1


def test_audit_can_verify_a_requested_subset_of_a_superset_cycle(tmp_path):
    """A 491-condition L2 session can be audited from a later 497 cycle.

    The extra six conditions must not be treated as required rows for the
    session, but the requested 491 conditions still need exact receipts,
    scoped trades, participant roles and canonical taker coverage.
    """
    coverage = tmp_path / 'coverage.jsonl'
    universe = tmp_path / 'universe.json'
    snapshot_path = tmp_path / 'cycle-universe.json'
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'

    rows = [{'conditionId': A}, {'conditionId': B}]
    digest = _canonical_sha(rows)
    snapshot_path.write_text(json.dumps({
        'schema': 'poly_weather.gt_universe_snapshot_v1',
        'sha256': digest,
        'rows': rows,
    }))
    universe.write_text(json.dumps([{'conditionId': A}]))
    cycle = _cycle_receipt(
        run_id='superset', cycle=1, cutoff=100, finished=300,
        planned=2, completed=2, universe_snapshot_path=str(snapshot_path),
        universe_sha256=digest, universe_conditions=2)
    _write_jsonl(coverage, [
        cycle,
        _market_receipt(run_id='superset', cycle=1, cond=A,
                        cutoff=100, fetched=200, universe_sha256=digest),
        _market_receipt(run_id='superset', cycle=1, cond=B,
                        cutoff=100, fetched=200, universe_sha256=digest),
    ])
    trade = dict(
        _trade(ts=150, ingest=180, cond=A),
        marketRole='taker',
        marketRoleSource='api_taker_only_comparison',
    )
    _write_jsonl(trades, [trade])
    _write_jsonl(gt, [trade])

    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        trades_path=trades,
        universe_path=universe,
        allow_universe_superset=True,
    )

    assert result['status'] == 'PASS'
    assert result['checks']['selected_cycle_matches_current_universe'] is True
    assert result['coverage']['realtime_expected_rows'] == 1
    assert result['coverage']['matched_realtime_rows'] == 1


def test_superset_mode_fails_closed_when_no_cycle_covers_requested_universe(
        tmp_path):
    coverage = tmp_path / 'coverage.jsonl'
    universe = tmp_path / 'universe.json'
    snapshot_path = tmp_path / 'cycle-universe.json'
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'

    universe.write_text(json.dumps([{'conditionId': B}]))
    rows = [{'conditionId': A}]
    digest = _canonical_sha(rows)
    snapshot_path.write_text(json.dumps({
        'schema': 'poly_weather.gt_universe_snapshot_v1',
        'sha256': digest,
        'rows': rows,
    }))
    _write_jsonl(coverage, [
        _cycle_receipt(
            run_id='other', cycle=1, cutoff=100, finished=300,
            planned=1, completed=1, universe_snapshot_path=str(snapshot_path),
            universe_sha256=digest, universe_conditions=1),
        _market_receipt(
            run_id='other', cycle=1, cond=A, cutoff=100, fetched=200,
            universe_sha256=digest),
    ])
    _write_jsonl(gt, [])
    _write_jsonl(trades, [])

    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        trades_path=trades,
        universe_path=universe,
        allow_universe_superset=True,
    )

    assert result['status'] == 'INCOMPLETE'
    assert result['selected_cycle'] is None
    assert result['checks']['selected_cycle_valid'] is False


def test_audit_rejects_legacy_unclassified_role_receipts(tmp_path):
    coverage = tmp_path / 'coverage.jsonl'
    universe = tmp_path / 'universe.json'
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'
    universe.write_text(json.dumps([{'conditionId': A}]))
    _write_jsonl(coverage, [
        _cycle_receipt(run_id='legacy', cycle=1, cutoff=100, finished=300,
                       planned=1, completed=1),
        _market_receipt(run_id='legacy', cycle=1, cond=A, cutoff=100,
                        fetched=200, role_complete=False),
    ])
    _write_jsonl(gt, [])
    _write_jsonl(trades, [])

    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        trades_path=trades,
        universe_path=universe,
    )

    assert result['status'] == 'INCOMPLETE'
    assert result['selected_cycle'] is None
    assert result['checks']['all_receipts_role_classified'] is False


def test_audit_fails_closed_when_matched_gt_row_has_no_role(tmp_path):
    coverage = tmp_path / 'coverage.jsonl'
    universe = tmp_path / 'universe.json'
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'
    universe.write_text(json.dumps([{'conditionId': A}]))
    _write_jsonl(coverage, [
        _cycle_receipt(run_id='fixed', cycle=1, cutoff=100, finished=300,
                       planned=1, completed=1),
        _market_receipt(run_id='fixed', cycle=1, cond=A, cutoff=100,
                        fetched=200),
    ])
    trade = _trade(ts=150, ingest=180, cond=A)
    _write_jsonl(trades, [trade])
    _write_jsonl(gt, [trade])

    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        trades_path=trades,
        universe_path=universe,
    )

    assert result['status'] == 'FAIL'
    assert result['coverage']['gt_unclassified_role_rows'] == 1
    assert result['checks']['expected_gt_rows_role_classified'] is False


def test_audit_separates_full_participants_from_canonical_taker_gt(tmp_path):
    coverage = tmp_path / 'coverage.jsonl'
    universe = tmp_path / 'universe.json'
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'
    participants = tmp_path / 'participants.jsonl'
    universe.write_text(json.dumps([{'conditionId': A}]))
    _write_jsonl(coverage, [
        _cycle_receipt(run_id='fixed', cycle=1, cutoff=100, finished=300,
                       planned=1, completed=1),
        _market_receipt(run_id='fixed', cycle=1, cond=A, cutoff=100,
                        fetched=200, taker_prints=1, maker_prints=1),
    ])
    taker = dict(
        _trade(ts=150, ingest=180, cond=A, wallet='0xbuyer'),
        side='BUY',
        marketRole='taker',
        marketRoleSource='api_taker_only_comparison',
    )
    maker = dict(
        _trade(ts=150, ingest=180, cond=A, wallet='0xseller'),
        side='SELL',
        marketRole='maker',
        marketRoleSource='api_taker_only_comparison',
    )
    _write_jsonl(trades, [taker, maker])
    _write_jsonl(participants, [taker, maker])

    # The canonical tape contains exactly one taker row per match.
    _write_jsonl(gt, [taker])
    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        participants_path=participants,
        trades_path=trades,
        universe_path=universe,
    )
    assert result['status'] == 'PASS'
    assert result['coverage']['matched_realtime_rows'] == 2
    assert result['coverage']['gt_taker_rows_expected'] == 1
    assert result['coverage']['gt_taker_rows_missing'] == 0

    # Losing the canonical taker print is a hard failure even when the
    # participant role ledger contains both sides.
    _write_jsonl(gt, [])
    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        participants_path=participants,
        trades_path=trades,
        universe_path=universe,
    )
    assert result['status'] == 'FAIL'
    assert result['coverage']['gt_taker_rows_missing'] == 1


def test_audit_does_not_expect_trades_after_frozen_window_end(tmp_path):
    coverage = tmp_path / 'coverage.jsonl'
    universe = tmp_path / 'universe.json'
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'
    universe.write_text(json.dumps([{'conditionId': A}]))
    cycle = _cycle_receipt(
        run_id='fixed', cycle=1, cutoff=100, finished=300,
        planned=1, completed=1)
    cycle['window_end_epoch'] = 150
    _write_jsonl(coverage, [
        cycle,
        _market_receipt(run_id='fixed', cycle=1, cond=A, cutoff=100,
                        fetched=220, taker_prints=1, maker_prints=0),
    ])
    inside = dict(
        _trade(ts=140, ingest=180, cond=A),
        marketRole='taker',
        marketRoleSource='api_taker_only_comparison',
    )
    after = dict(
        _trade(ts=160, ingest=180, cond=A),
        marketRole='taker',
        marketRoleSource='api_taker_only_comparison',
    )
    _write_jsonl(gt, [inside])
    _write_jsonl(trades, [inside, after])

    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        trades_path=trades,
        universe_path=universe,
    )
    assert result['status'] == 'PASS'
    assert result['coverage']['realtime_expected_rows'] == 1
    assert result['coverage']['realtime_after_market_fetch'] == 1


def test_audit_reports_role_view_reconciliation_diagnostics(tmp_path):
    coverage = tmp_path / 'coverage.jsonl'
    universe = tmp_path / 'universe.json'
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'
    participants = tmp_path / 'participants.jsonl'
    universe.write_text(json.dumps([{'conditionId': A}]))
    cycle = _cycle_receipt(
        run_id='fixed', cycle=1, cutoff=100, finished=300,
        planned=1, completed=1)
    cycle['role_view_full_missing_taker'] = 1
    cycle['role_view_full_only_makers'] = 2
    _write_jsonl(coverage, [
        cycle,
        _market_receipt(
            run_id='fixed', cycle=1, cond=A, cutoff=100, fetched=200,
            role_view_full_missing_taker=1,
            role_view_full_only_makers=2),
    ])
    _write_jsonl(gt, [])
    _write_jsonl(trades, [])
    _write_jsonl(participants, [])

    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        trades_path=trades,
        universe_path=universe,
        participants_path=participants,
    )

    assert result['status'] == 'PASS'
    assert result['selected_cycle']['role_view_full_missing_taker'] == 1
    assert result['selected_cycle']['role_view_full_only_makers'] == 2
    assert result['coverage']['role_view_full_missing_taker'] == 1
    assert result['coverage']['role_view_full_only_makers'] == 2


def test_audit_verifies_cycle_embedded_universe_snapshot(tmp_path):
    coverage = tmp_path / 'coverage.jsonl'
    universe = tmp_path / 'universe.json'
    snapshot_path = tmp_path / 'cycle-universe.json'
    gt = tmp_path / 'gt.jsonl'
    trades = tmp_path / 'trades.jsonl'
    participants = tmp_path / 'participants.jsonl'
    rows = [{'conditionId': A}, {'conditionId': B}]
    digest = _canonical_sha(rows)
    universe.write_text(json.dumps(rows))
    snapshot_path.write_text(json.dumps({
        'schema': 'poly_weather.gt_universe_snapshot_v1',
        'sha256': digest,
        'rows': rows,
    }, sort_keys=True))
    identity = {
        'universe_sha256': digest,
        'universe_snapshot_path': str(snapshot_path),
        'universe_conditions': 2,
        'universe_tokens': 0,
    }
    _write_jsonl(coverage, [
        _cycle_receipt(
            run_id='fixed', cycle=1, cutoff=100, finished=300,
            planned=2, completed=2, window_end_epoch=190, **identity),
        _market_receipt(
            run_id='fixed', cycle=1, cond=A, cutoff=100, fetched=200,
            **identity),
        _market_receipt(
            run_id='fixed', cycle=1, cond=B, cutoff=100, fetched=210,
            **identity),
    ])
    _write_jsonl(gt, [])
    _write_jsonl(trades, [])
    _write_jsonl(participants, [])

    result = audit.audit_trade_tape_coverage(
        coverage_path=coverage,
        gt_path=gt,
        trades_path=trades,
        universe_path=universe,
        participants_path=participants,
    )

    assert result['status'] == 'PASS'
    assert result['checks']['cycle_universe_snapshot_valid'] is True
    assert result['selected_cycle']['universe_sha256'] == digest
    assert result['coverage']['selected_cycle_universe_sha256'] == digest
