#!/usr/bin/env python3
"""Tests for frozen-tape structural audit helpers."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_frozen_tape as aft


def test_valid_condition_id():
    assert aft._valid_cond('0x' + 'a' * 64)
    assert not aft._valid_cond('0x' + 'g' * 64)
    assert not aft._valid_cond('a' * 66)


def test_books_audit_flags_duplicate_crossed_and_bad_price():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'books.jsonl')
        rows = [
            dict(ts=10, cond='0x' + 'a' * 64, yes_bid=0.4, yes_ask=0.5,
                 no_bid=0.5, no_ask=0.6, yes_bid_sz=1, yes_ask_sz=1,
                 no_bid_sz=1, no_ask_sz=1),
            dict(ts=10, cond='0x' + 'a' * 64, yes_bid=0.4, yes_ask=0.5,
                 no_bid=0.5, no_ask=0.6, yes_bid_sz=1, yes_ask_sz=1,
                 no_bid_sz=1, no_ask_sz=1),
            dict(ts=11, cond='0x' + 'b' * 64, yes_bid=0.6, yes_ask=0.5,
                 no_bid=0.4, no_ask=0.5, yes_bid_sz=-1, yes_ask_sz=1,
                 no_bid_sz=1, no_ask_sz=1),
        ]
        with open(path, 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        out = aft.audit_books(path)
        assert out['rows'] == 3
        assert out['duplicate_cond_ts'] == 1
        assert out['crossed'] == 1
        assert out['negative_size'] == 1
        assert out['unique_conditions'] == 2


def test_window_coverage_includes_boundary_gaps():
    out = aft.window_coverage([0, 50, 200, 950], 0, 1000, max_gap=100)
    assert out['snapshots'] == 4
    assert out['silence_s'] == 900
    assert abs(out['coverage'] - 0.10) < 1e-12
    assert out['max_internal_gap_s'] == 750
    assert out['gaps_over_threshold'] == 2


def test_books_audit_adds_window_coverage():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'books.jsonl')
        rows = [dict(ts=100, cond='0x' + 'a' * 64, yes_bid=0.4,
                     yes_ask=0.5, no_bid=0.5, no_ask=0.6,
                     yes_bid_sz=1, yes_ask_sz=1, no_bid_sz=1, no_ask_sz=1),
                dict(ts=86500, cond='0x' + 'a' * 64, yes_bid=0.4,
                     yes_ask=0.5, no_bid=0.5, no_ask=0.6,
                     yes_bid_sz=1, yes_ask_sz=1, no_bid_sz=1, no_ask_sz=1)]
        with open(path, 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        out = aft.audit_books(path, window_starts=[100])
        cov = out['window_coverage_600s']['1970-01-01T00:01:40Z']
        assert cov['snapshots'] == 1
        assert cov['coverage'] == 0.0


def test_activity_uses_end_date_12z_window():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, '2026-10-15_24h.jsonl')
        rows = [
            dict(proxyWallet='0xabc', timestamp=1791979208, type='TRADE',
                 conditionId='0x' + 'a' * 64, title='highest temperature x'),
            dict(proxyWallet='0xabc', timestamp=1791979199, type='TRADE',
                 conditionId='0x' + 'b' * 64, title='highest temperature y'),
        ]
        with open(path, 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        out = aft.audit_activity([path])
        assert out['files'] == 1
        assert out['rows'] == 2
        assert out['per_file']['2026-10-15_24h.jsonl']['outside'] == 1


def test_prints_audit_detects_duplicate_full_key():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'gt.jsonl')
        row = dict(ts=10, cond='0x' + 'a' * 64, price=0.4, size=5,
                   side='BUY', asset='1', wallet='w')
        with open(path, 'w') as fh:
            fh.write(json.dumps(row) + '\n')
            fh.write(json.dumps(row) + '\n')
        out = aft.audit_prints(path)
        assert out['rows'] == 2
        assert out['duplicate_full_key'] == 1


if __name__ == '__main__':
    raise SystemExit('run with pytest')
