import json
import tempfile

import pytest
from pathlib import Path

import target_event_logic as tel


def row(**overrides):
    base = dict(
        cond='c1',
        event='highest-temperature-in-denver-on-october-14-2026',
        first_side='yes',
        first_price=0.10,
        yes_shares=5.0,
        no_shares=5.0,
        merged=5.0,
        pair_cost=0.94,
        pair_lock=0.30,
        residual=0.0,
        total=0.30,
        both_sides=True,
        event_bucket_count=11,
        target_event_n=5,
    )
    base.update(overrides)
    return base


def test_summarize_keeps_pair_lock_and_residual_separate():
    out = tel.summarize([
        row(),
        row(cond='c2', pair_cost=1.03, pair_lock=-0.15, residual=-0.50, total=-0.65),
    ])
    assert out['conditions'] == 2
    assert out['paired'] == 2
    assert out['completion'] == 1.0
    assert out['pair_lock'] == 0.15
    assert out['residual'] == -0.50
    assert out['total'] == pytest.approx(-0.35)
    assert out['edge_c'] == pytest.approx(-1.75)


def test_event_summaries_group_by_city_date_not_calendar_window():
    rows = [
        row(cond='c1'),
        row(cond='c2', first_side='no', first_price=0.84),
        row(cond='c3', event='highest-temperature-in-busan-on-october-14-2026'),
    ]
    events = tel.event_summaries(rows)
    assert len(events) == 2
    denver = next(e for e in events if 'denver' in e['event'])
    assert denver['target_event_n'] == 2
    assert denver['first_yes'] == 1
    assert denver['first_no'] == 1
    assert denver['mixed_first_side'] is True


def test_price_band_label_has_no_side_prefix():
    assert tel.first_price_band(0.02) == '0.00-0.05'


def test_bucket_geometry_detects_contiguous_range():
    rows = [
        row(cond='c1', bucket='18°C', first_side='yes'),
        row(cond='c2', bucket='19°C', first_side='no'),
        row(cond='c3', bucket='20°C', first_side='yes'),
    ]
    geom = tel.bucket_geometry(rows)
    assert geom['numeric_events'] == 1
    assert geom['contiguous_events'] == 1
    assert geom['gapped_events'] == 0
    assert set(geom['position_summary']) == {'0.00', '0.50', '1.00'}


def test_bucket_geometry_detects_gap():
    rows = [
        row(cond='c1', bucket='18°C'),
        row(cond='c2', bucket='20°C'),
        row(cond='c3', bucket='21°C'),
    ]
    geom = tel.bucket_geometry(rows)
    assert geom['contiguous_events'] == 0
    assert geom['gapped_events'] == 1


def test_pair_cost_grouping_uses_completed_pairs_only():
    rows = [
        row(cond='c1', both_sides=True, pair_cost=0.98),
        row(cond='c2', both_sides=False, pair_cost=None, pair_lock=0.0),
    ]
    report = tel.build_report(rows)
    assert report['by_pair_cost']['pc<=1']['conditions'] == 1
    assert report['by_pair_cost']['pc>1']['conditions'] == 0
    assert report['all']['completion'] == 0.5


def test_load_rows_rejects_missing_event_or_cond():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'bad.json'
        path.write_text(json.dumps({'rows': [{'event': 'x'}]}))
        try:
            tel.load_rows(path)
        except ValueError as exc:
            assert 'lacks event/cond' in str(exc)
        else:
            raise AssertionError('expected ValueError')


def test_render_markdown_contains_event_level_sections():
    report = tel.build_report([row()])
    text = tel.render_markdown(report)
    assert '# Target Event-Level Logic Report' in text
    assert '## First-leg direction' in text
    assert '## Pair-cost state' in text
    assert '## Event-level concentration' in text
