#!/usr/bin/env python3
"""Offline regression for adverse_selection (mid-drift mechanism test).

Run: python3 scripts/test_adverse_selection.py
"""
import hashlib
import json
import os
import sys
import types
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import adverse_selection as ad


def test_overall_summary_reports_both_horizons():
    rows = [
        dict(drift_600=0.01, drift_3600=-0.02),
        dict(drift_600=-0.03, drift_3600=-0.01),
        dict(drift_600=None, drift_3600=0.00),
    ]
    out = ad.overall_summary(rows)
    assert out['600']['n'] == 2
    assert abs(out['600']['median_drift'] + 0.01) < 1e-12
    assert out['3600']['n'] == 3
    assert abs(out['3600']['median_drift'] - (-0.01)) < 1e-12


def test_overall_summary_zero_samples_uses_numeric_gate_sentinels():
    out = ad.overall_summary([])
    for horizon in ('600', '3600'):
        assert out[horizon]['n'] == 0
        assert out[horizon]['mean_drift'] == 0.0
        assert out[horizon]['median_drift'] == 0.0
        assert out[horizon]['pickoff_frac'] == 0.0


def main():
    idx = {('c1', 'yes'): [(0, 0.30), (900, 0.28), (4000, 0.26), (9000, 0.25)]}
    # fill at t=100, price 0.30 -> +10min uses the 900s snapshot (0.28)
    f = dict(cond='c1', leg='yes', price=0.30, size=10, print_ts=100,
             slug='highest-temperature-in-nyc-on-october-17-2026-28c')
    rows = ad.fill_drifts([f], idx, city_map={'c1': ('nyc', '28C')})
    assert len(rows) == 1, rows
    r = rows[0]
    assert r['city'] == 'nyc'
    assert abs(r['drift_600'] - (-0.02)) < 1e-9, r
    assert abs(r['drift_3600'] - (-0.04)) < 1e-9, r
    # stale base (>600s old) -> dropped
    f2 = dict(f, print_ts=2000)
    assert ad.fill_drifts([f2], idx) == []
    # target beyond slack -> that horizon is None, fill still kept via base
    idx2 = {('c1', 'yes'): [(0, 0.31), (900, 0.30)]}
    f3 = dict(f, print_ts=100)
    rows3 = ad.fill_drifts([f3], idx2)
    assert len(rows3) == 1 and rows3[0]['drift_600'] == 0.30 - 0.30
    assert rows3[0]['drift_3600'] is None
    print("mid lookup + drift math                   : OK")

    arows = [dict(city='a', drift_600=-0.01, drift_3600=-0.02),
             dict(city='a', drift_600=0.02, drift_3600=+0.01),
             dict(city='b', drift_600=None, drift_3600=None)]
    overall = ad.overall_summary(arows)
    assert overall['600']['n'] == 2 and overall['3600']['n'] == 2
    assert abs(overall['3600']['mean_drift'] + 0.005) < 1e-9
    print("overall markout aggregation              : OK")
    agg = ad.by_city(arows, 3600)
    assert agg['a']['n'] == 2 and abs(agg['a']['mean_drift'] + 0.005) < 1e-9
    assert abs(agg['a']['pickoff_frac'] - 0.5) < 1e-9
    assert 'b' not in agg                     # all-None city drops out
    print("by_city aggregation                       : OK")
    print("ALL ADVERSE_SELECTION TESTS PASSED")


if __name__ == '__main__':
    main()


def _write_events(path, rows):
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_markout_payload_filters_by_booking_ts_dedupes_and_includes_complete(tmp_path, monkeypatch):
    events_path = tmp_path / 'events.jsonl'
    slug = 'highest-temperature-in-nyc-on-october-17-2026-28c'
    end = '2026-10-17T20:00:00Z'
    fill = dict(ev='fill', ts=100, print_ts=100, cond='c1', leg='yes',
                price=0.30, size=10, slug=slug, end=end)
    complete = dict(ev='complete', ts=200, print_ts=200, cond='c2', leg='no',
                    price=0.40, size=5, slug=slug, end=end)
    outside = dict(ev='fill', ts=300, print_ts=100, cond='c3', leg='yes',
                   price=0.50, size=5, slug=slug, end=end)
    sha = _write_events(events_path, [fill, fill, complete, outside])

    purchases, provenance = ad.load_purchase_events(
        str(tmp_path), since=100, until=200)
    assert len(purchases) == 2
    assert provenance['selected_purchases'] == 3
    assert provenance['unique_purchases'] == 2
    assert provenance['source_events_sha256'] == sha

    idx = {
        ('c1', 'yes'): [(100, 0.30), (700, 0.31), (3700, 0.29)],
        ('c2', 'no'): [(200, 0.40), (800, 0.39), (3800, 0.41)],
    }
    books_path = tmp_path / 'books.jsonl'
    empty_books_path = tmp_path / 'books_empty.jsonl'
    books_path.write_text(json.dumps(dict(
        cond='c1', ts=100, yes_bid=0.30, yes_ask=0.30)) + '\n')
    empty_books_path.write_text('')
    book_provenance = dict(
        books=dict(path=str(books_path), exists=True,
                   size=books_path.stat().st_size,
                   sha256=hashlib.sha256(books_path.read_bytes()).hexdigest()),
        empty_books=dict(path=str(empty_books_path), exists=True, size=0,
                         sha256=hashlib.sha256(b'').hexdigest()),
        observation_cap=4200,
        max_observed_ts=3800,
    )
    payload = ad.build_markout_payload(
        purchases, idx, city_map={}, since=100, until=200,
        provenance=provenance, book_provenance=book_provenance)
    assert payload['purchases'] == 2
    assert payload['source_events']['selected_purchases'] == 3
    assert payload['source_events']['unique_purchases'] == 2
    assert payload['source_events']['sha256'] == sha
    assert payload['overall']['600']['n'] == 2
    assert payload['overall']['3600']['n'] == 2
    assert payload['by_city']['nyc']['n'] == 2
    assert payload['provenance']['book_tape']['sha256'] == hashlib.sha256(
        books_path.read_bytes()).hexdigest()
    assert payload['provenance']['empty_books']['path'] == str(empty_books_path)


def test_load_mid_index_caps_and_dedupes_book_observations(monkeypatch):
    rows = [
        ('books', 1, dict(cond='c1', ts=100, yes_bid=0.3, yes_ask=0.4)),
        ('books', 2, dict(cond='c1', ts=100, yes_bid=0.32, yes_ask=0.42)),
        ('books', 3, dict(cond='c1', ts=4400, yes_bid=0.35, yes_ask=0.45)),
        ('books', 4, dict(cond='c1', ts=4401, yes_bid=0.99, yes_ask=1.0)),
    ]
    monkeypatch.setattr(ad.book_tape, 'iter_rows', lambda *a, **k: iter(rows))
    idx = ad.load_mid_index({'c1'}, books_path='unused', until=200,
                            max_horizon=3600, slack=600)
    assert idx[('c1', 'yes')] == [(100, 0.37), (4400, 0.4)]
    assert max(ts for ts, _mid in idx[('c1', 'yes')]) == 4400


def test_load_mid_index_uses_strict_book_parser(monkeypatch):
    seen = {}

    def fake_iter_rows(*args, **kwargs):
        seen.update(kwargs)
        return iter(())

    monkeypatch.setattr(ad.book_tape, 'iter_rows', fake_iter_rows)
    ad.load_mid_index({'c1'}, books_path='data/tape/books.jsonl',
                      until=200, max_horizon=3600, slack=600)
    assert seen['strict'] is True


def test_load_purchase_events_rejects_future_print_timestamp(tmp_path):
    events_path = tmp_path / 'events.jsonl'
    _write_events(events_path, [dict(
        ev='fill', ts=100, print_ts=200, cond='c1', leg='yes',
        price=0.30, size=5)])
    with pytest.raises(ValueError, match='print_ts|future'):
        ad.load_purchase_events(
            str(tmp_path), since=100, until=200,
            events_path=str(events_path))


def test_event_slug_metadata_wins_over_legacy_city_map():
    slug = 'highest-temperature-in-nyc-on-october-17-2026-28c'
    f = dict(ev='fill', ts=100, print_ts=100, cond='c1', leg='yes',
             price=0.30, size=10, slug=slug,
             end='2026-10-17T20:00:00Z')
    idx = {('c1', 'yes'): [(100, 0.30), (700, 0.29), (3700, 0.28)]}
    rows = ad.fill_drifts(
        [f], idx, city_map={'c1': ('atlanta', '28C')})
    assert rows[0]['city'] == 'nyc'


def test_load_purchase_events_rejects_boolean_numeric_fields(tmp_path):
    events_path = tmp_path / 'events.jsonl'
    _write_events(events_path, [dict(
        ev='fill', ts=100, print_ts=100, cond='c1', leg='yes',
        price=True, size=5)])
    with pytest.raises(ValueError, match='malformed purchase'):
        ad.load_purchase_events(
            str(tmp_path), since=100, until=200,
            events_path=str(events_path))


def test_fill_drifts_uses_requested_slack():
    f = dict(ev='fill', ts=100, print_ts=100, cond='c1', leg='yes',
             price=0.30, size=10)
    idx = {('c1', 'yes'): [(100, 0.30), (1100, 0.25)]}
    assert ad.fill_drifts(
        [f], idx, horizons=(600,), slack=300)[0]['drift_600'] is None
    assert ad.fill_drifts(
        [f], idx, horizons=(600,), slack=500)[0]['drift_600'] == pytest.approx(-0.05)


def test_cli_writes_window_bound_provenance(tmp_path, monkeypatch):
    slug = 'highest-temperature-in-nyc-on-october-17-2026-28c'
    events_path = tmp_path / 'events.jsonl'
    sha = _write_events(events_path, [
        dict(ev='fill', ts=100, print_ts=100, cond='c1', leg='yes',
             price=0.30, size=10, slug=slug,
             end='2026-10-17T20:00:00Z'),
        dict(ev='complete', ts=200, print_ts=200, cond='c2', leg='no',
             price=0.40, size=5, slug=slug,
             end='2026-10-17T20:00:00Z'),
    ])
    rows = []
    for cond, leg, base, fill_ts in (
            ('c1', 'yes', 0.30, 100), ('c2', 'no', 0.40, 200)):
        rows.extend([
            ('books', 1, dict(cond=cond, ts=fill_ts,
                              **{f'{leg}_bid': base, f'{leg}_ask': base})),
            ('books', 2, dict(cond=cond, ts=fill_ts + 600,
                              **{f'{leg}_bid': base, f'{leg}_ask': base})),
            ('books', 3, dict(cond=cond, ts=fill_ts + 3600,
                              **{f'{leg}_bid': base, f'{leg}_ask': base})),
        ])
    monkeypatch.setattr(ad.book_tape, 'iter_rows', lambda *a, **k: iter(rows))
    monkeypatch.setitem(sys.modules, 'city_pnl', types.SimpleNamespace(
        cond_city_map=lambda: {}))
    out = tmp_path / 'markout.json'
    books_path = tmp_path / 'books.jsonl'
    empty_books_path = tmp_path / 'books_empty.jsonl'
    books_path.write_text(json.dumps(dict(
        cond='c1', ts=100, yes_bid=0.30, yes_ask=0.30)) + '\n')
    empty_books_path.write_text('')
    monkeypatch.setattr(sys, 'argv', [
        'adverse_selection.py', '--dir', str(tmp_path),
        '--since', '100', '--until', '200', '--json', str(out), '--top', '1',
        '--books', str(books_path), '--empty-books', str(empty_books_path),
    ])
    ad.main()
    payload = json.loads(out.read_text())
    assert payload['purchases'] == 2
    assert payload['source_events']['sha256'] == sha
    assert payload['source_events']['selected_purchases'] == 2
    assert payload['overall']['600']['n'] == 2
    assert payload['provenance']['max_observed_ts'] <= (
        payload['provenance']['observation_cap'])


def test_load_purchase_events_rejects_torn_or_malformed_ledger(tmp_path):
    events_path = tmp_path / 'events.jsonl'
    event = dict(ev='fill', ts=100, print_ts=100, cond='c1', leg='yes',
                 price=0.30, size=5)
    events_path.write_bytes(json.dumps(event).encode())
    with pytest.raises(ValueError, match='final newline|malformed'):
        ad.load_purchase_events(
            str(tmp_path), since=100, until=200,
            events_path=str(events_path))
    events_path.write_text(json.dumps(event) + '\nnot-json\n')
    with pytest.raises(ValueError, match='malformed event JSON'):
        ad.load_purchase_events(
            str(tmp_path), since=100, until=200,
            events_path=str(events_path))


def test_purchase_identity_ignores_booking_ts_when_print_ts_exists(tmp_path):
    events_path = tmp_path / 'events.jsonl'
    first = dict(ev='fill', ts=100, print_ts=90, cond='c1', leg='yes',
                 price=0.30, size=5)
    second = dict(first, ts=101)
    _write_events(events_path, [first, second])

    purchases, provenance = ad.load_purchase_events(
        str(tmp_path), since=50, until=200, events_path=str(events_path))

    assert len(purchases) == 1
    assert provenance['selected_purchases'] == 2
    assert provenance['unique_purchases'] == 1


def test_purchase_print_before_study_since_is_rejected(tmp_path):
    events_path = tmp_path / 'events.jsonl'
    _write_events(events_path, [dict(
        ev='fill', ts=100, print_ts=40, cond='c1', leg='yes',
        price=0.30, size=5)])

    with pytest.raises(ValueError, match='pre-study|precedes study since'):
        ad.load_purchase_events(
            str(tmp_path), since=50, until=200, events_path=str(events_path))


def test_load_mid_index_rejects_torn_book_tape(tmp_path):
    books_path = tmp_path / 'books.jsonl'
    books_path.write_text(json.dumps(dict(
        cond='c1', ts=100, yes_bid=0.3, yes_ask=0.4)))
    with pytest.raises(ValueError, match='final newline|book tape'):
        ad.load_mid_index({'c1'}, books_path=str(books_path), until=200)


def test_load_mid_index_rejects_crossed_or_incomplete_quotes(tmp_path):
    books_path = tmp_path / 'books.jsonl'
    books_path.write_text(json.dumps(dict(
        cond='c1', ts=100, yes_bid=0.9, yes_ask=0.1)) + '\n')
    with pytest.raises(ValueError, match='crossed|invalid'):
        ad.load_mid_index({'c1'}, books_path=str(books_path), until=200)
    books_path.write_text(json.dumps(dict(
        cond='c1', ts=100, yes_bid=0.3)) + '\n')
    with pytest.raises(ValueError, match='incomplete|invalid'):
        ad.load_mid_index({'c1'}, books_path=str(books_path), until=200)


def test_purchase_identity_dedupes_near_duplicate_quote_provenance(tmp_path):
    events_path = tmp_path / 'events.jsonl'
    fill = dict(ev='fill', ts=100, print_ts=100, cond='c1', leg='yes',
                price=0.30, size=5, q_bid=0.20)
    _write_events(events_path, [
        fill,
        dict(fill, q_bid=0.21, sleeves=['q'],
             sleeve_alloc={'q': 1.0}),
        dict(fill, price='0.30', size=5.0),
    ])
    purchases, provenance = ad.load_purchase_events(
        str(tmp_path), since=100, until=200,
        events_path=str(events_path))
    assert len(purchases) == 1
    assert provenance['selected_purchases'] == 3
    assert provenance['unique_purchases'] == 1


def test_build_markout_rejects_empty_book_tape_with_samples(tmp_path):
    events_path = tmp_path / 'events.jsonl'
    _write_events(events_path, [dict(
        ev='fill', ts=100, print_ts=100, cond='c1', leg='yes',
        price=0.30, size=5, slug='highest-temperature-in-nyc-on-october-17-2026-28c')])
    purchases, provenance = ad.load_purchase_events(
        str(tmp_path), since=100, until=200)
    books_path = tmp_path / 'books.jsonl'
    empty_books_path = tmp_path / 'books_empty.jsonl'
    books_path.write_text('')
    empty_books_path.write_text('')
    book_provenance = dict(
        books=dict(path=str(books_path), exists=True, size=0,
                   sha256=hashlib.sha256(b'').hexdigest()),
        empty_books=dict(path=str(empty_books_path), exists=True, size=0,
                         sha256=hashlib.sha256(b'').hexdigest()),
    )
    idx = {('c1', 'yes'): [(100, 0.3), (700, 0.3)]}
    with pytest.raises(ValueError, match='empty|book tape'):
        ad.build_markout_payload(
            purchases, idx, city_map={}, since=100, until=200,
            provenance=provenance, book_provenance=book_provenance)
