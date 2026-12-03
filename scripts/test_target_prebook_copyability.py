#!/usr/bin/env python3
"""Tests for Stage AD pre-signal-book copyability diagnostics."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/target_prebook_copyability.py'


def _load_module():
    if not SCRIPT.exists():
        raise FileNotFoundError(SCRIPT)
    spec = importlib.util.spec_from_file_location(
        'target_prebook_copyability_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))


def _signal(cond='0xc1', ts=100.0, size=10.0, price=0.20):
    return {
        'event': 'event-a',
        'cond': cond,
        'side': 'yes',
        'signal_ts': ts,
        'exec_ts': ts + 5,
        'target_size': size,
        'signal_price': price,
        'source_role': 'taker',
        '_signal_date': '2026-10-14',
        '_event_date': '2026-10-15',
    }


def _book(ts, cond='0xc1', *, bid=0.10, ask=0.20, bid_sz=50.0,
          ask_sz=100.0):
    return {
        'ts': ts, 'cond': cond,
        'yes_bid': bid, 'yes_ask': ask,
        'yes_bid_sz': bid_sz, 'yes_ask_sz': ask_sz,
        'no_bid': 1 - ask, 'no_ask': 1 - bid,
        'no_bid_sz': ask_sz, 'no_ask_sz': bid_sz,
    }


def test_load_prebook_signals_never_uses_future_book(tmp_path):
    module = _load_module()
    books = tmp_path / 'books.jsonl'
    empty = tmp_path / 'books_empty.jsonl'
    _write_jsonl(books, [_book(90.0), _book(101.0, bid=0.30, ask=0.40)])
    _write_jsonl(empty, [])
    out = module.load_prebook_signals(
        [_signal()], books, empty, max_age=300.0)
    assert len(out) == 1
    assert out[0]['pre_book_ts'] == pytest.approx(90.0)
    assert out[0]['pre_book_age'] == pytest.approx(10.0)
    assert out[0]['pre_book']['yes_ask'] == pytest.approx(0.20)
    assert out[0]['exec_ts'] == pytest.approx(105.0)


def test_load_prebook_signals_empty_tombstone_does_not_fall_through(tmp_path):
    module = _load_module()
    books = tmp_path / 'books.jsonl'
    empty = tmp_path / 'books_empty.jsonl'
    _write_jsonl(books, [_book(80.0), _book(101.0, bid=0.30, ask=0.40)])
    _write_jsonl(empty, [{'ts': 90.0, 'cond': '0xc1', 'empty': True}])
    out = module.load_prebook_signals([_signal()], books, empty)
    assert out[0]['pre_book'] is None
    assert out[0]['pre_book_ts'] == pytest.approx(90.0)
    assert out[0]['pre_book_age'] == pytest.approx(10.0)


def test_extract_prebook_features_uses_only_yes_side_and_fixed_arithmetic():
    module = _load_module()
    signal = {
        **_signal(size=25.0, price=0.18),
        'pre_book': _book(90.0, bid=0.10, ask=0.20,
                          bid_sz=40.0, ask_sz=100.0),
        'pre_book_ts': 90.0,
        'pre_book_age': 10.0,
    }
    target = {
        'target_size': 25.0, 'signal_price': 0.18,
        'days_to_event': 1, 'ladder_position': 0.75,
    }
    row = module.extract_prebook_features(signal, target)
    assert row['pre_book_age'] == pytest.approx(10.0)
    assert row['pre_yes_mid'] == pytest.approx(0.15)
    assert row['pre_spread'] == pytest.approx(0.10)
    assert row['target_notional'] == pytest.approx(4.5)
    assert row['target_size_to_pre_ask_sz'] == pytest.approx(0.25)
    assert row['target_notional_to_pre_ask_notional'] == pytest.approx(0.225)
    assert row['signal_price_gap_to_pre_ask'] == pytest.approx(-0.02)
    assert row['signal_price_gap_to_pre_mid'] == pytest.approx(0.03)
    assert row['signal_price_gap_to_pre_bid'] == pytest.approx(0.08)


def test_extract_prebook_features_keeps_missing_prebook_explicit():
    module = _load_module()
    signal = {**_signal(), 'pre_book': None, 'pre_book_ts': 10.0,
              'pre_book_age': 90.0}
    row = module.extract_prebook_features(
        signal, {'target_size': 10.0, 'signal_price': 0.2,
                 'days_to_event': 1, 'ladder_position': 0.5})
    assert row['target_size'] == pytest.approx(10.0)
    assert row['pre_book_age'] is None
    assert row['pre_yes_ask'] is None
    assert row['target_size_to_pre_ask_sz'] is None
    assert row['signal_price_gap_to_pre_ask'] is None


def test_sample_rows_drops_tombstone_age_from_features_and_output(tmp_path):
    module = _load_module()
    sample_dir = tmp_path / 'sample'
    stage_ac = tmp_path / 'stage_ac'
    sample_dir.mkdir()
    stage_ac.mkdir()
    books = tmp_path / 'books.jsonl'
    empty = tmp_path / 'books_empty.jsonl'
    _write_jsonl(books, [_book(80.0)])
    _write_jsonl(empty, [{'ts': 90.0, 'cond': '0xc1', 'empty': True}])
    _write_jsonl(sample_dir / 'selected_signals_unfiltered.jsonl', [_signal()])
    (sample_dir / 'result.json').write_text(json.dumps({
        'sample': {
            'start_date': '2026-10-14', 'end_date': '2026-10-14',
            'books_path': str(books), 'empty_books_path': str(empty),
        },
    }))
    (sample_dir / 'AUDIT_UNFILTERED.json').write_text(
        json.dumps({'ok': True}))
    (stage_ac / 'RESULT.json').write_text('{}\n')
    (stage_ac / 'AUDIT.json').write_text('{}\n')
    target = {
        'signal_index': 0, 'target_size': 10.0, 'target_shares': 10.0,
        'target_cost': 2.0, 'target_fee': 0.0, 'payout': 8.0,
        'net_worst': 6.0, 'resolved': True,
        'pnl': 6.0, 'book_available': False,
        'signal_price': 0.20, 'days_to_event': 1.0,
        'ladder_position': 0.5,
    }
    out = module._sample_rows(
        'early', sample_dir, stage_ac, [{**target, 'sample': 'early'}], [])
    row = out['rows'][0]
    assert row['pre_book_available'] is False
    assert row['pre_book_age'] is None
    assert out['features']['pre_book_age']['count'] == 0
    assert out['coverage']['pre_book_age']['count'] == 0


def test_auc_copy_filled_handles_separation_and_ties():
    module = _load_module()
    rows = [
        {'copy_filled': True, 'x': 3.0},
        {'copy_filled': True, 'x': 4.0},
        {'copy_filled': False, 'x': 1.0},
        {'copy_filled': False, 'x': 2.0},
    ]
    assert module.auc_copy_filled(rows, 'x') == pytest.approx(1.0)
    tied = [
        {'copy_filled': True, 'x': 2.0},
        {'copy_filled': False, 'x': 2.0},
        {'copy_filled': False, 'x': 2.0},
    ]
    assert module.auc_copy_filled(tied, 'x') == pytest.approx(0.5)


def test_spearman_copy_fill_ratio_handles_monotonic_and_constant_values():
    module = _load_module()
    rows = [
        {'copy_fill_ratio': 0.1, 'x': 1.0},
        {'copy_fill_ratio': 0.2, 'x': 2.0},
        {'copy_fill_ratio': 0.3, 'x': 3.0},
    ]
    assert module.spearman_copy_fill_ratio(rows, 'x') == pytest.approx(1.0)
    reverse = [
        {'copy_fill_ratio': 0.1, 'x': 3.0},
        {'copy_fill_ratio': 0.2, 'x': 2.0},
        {'copy_fill_ratio': 0.3, 'x': 1.0},
    ]
    assert module.spearman_copy_fill_ratio(reverse, 'x') == pytest.approx(-1.0)
    constant = [
        {'copy_fill_ratio': 0.1, 'x': 1.0},
        {'copy_fill_ratio': 0.2, 'x': 1.0},
    ]
    assert module.spearman_copy_fill_ratio(constant, 'x') is None


def test_summarize_feature_reports_missingness_and_smd_direction():
    module = _load_module()
    rows = [
        {'copy_filled': True, 'copy_fill_ratio': 1.0, 'x': 3.0},
        {'copy_filled': True, 'copy_fill_ratio': 0.5, 'x': 4.0},
        {'copy_filled': False, 'copy_fill_ratio': 0.0, 'x': 1.0},
        {'copy_filled': False, 'copy_fill_ratio': 0.0, 'x': 2.0},
        {'copy_filled': False, 'copy_fill_ratio': 0.0, 'x': None},
    ]
    out = module.summarize_feature(rows, 'x')
    assert out['count'] == 4
    assert out['missing'] == 1
    assert out['missing_rate'] == pytest.approx(0.20)
    assert out['standardized_mean_difference'] > 0
    assert out['auc_copy_filled'] == pytest.approx(1.0)
    assert out['spearman_copy_fill_ratio'] > 0
