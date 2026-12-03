import pytest

import target_selection_match as tsm


def test_best_contiguous_window_uses_sum_and_tie_break():
    conds = ['a', 'b', 'c', 'd', 'e']
    mids = {'a': 0.05, 'b': 0.20, 'c': 0.40, 'd': 0.20, 'e': 0.05}
    assert tsm.best_contiguous_window(conds, mids, 3) == ['b', 'c', 'd']
    assert tsm.best_contiguous_window(conds, mids, 2) == ['b', 'c']


def test_center_window_clips_at_edges():
    conds = ['a', 'b', 'c', 'd', 'e']
    mids = {'a': 0.01, 'b': 0.02, 'c': 0.05, 'd': 0.70, 'e': 0.22}
    assert tsm.center_window(conds, mids, 3) == ['c', 'd', 'e']
    mids2 = {'a': 0.70, 'b': 0.20, 'c': 0.05, 'd': 0.03, 'e': 0.02}
    assert tsm.center_window(conds, mids2, 3) == ['a', 'b', 'c']


def test_mass_window_returns_smallest_window_covering_half():
    conds = ['a', 'b', 'c', 'd', 'e']
    mids = {'a': 0.05, 'b': 0.10, 'c': 0.60, 'd': 0.20, 'e': 0.05}
    assert tsm.mass_window(conds, mids, 0.5) == ['c']


def test_snapshot_latest_respects_cutoff_and_max_age():
    books = [
        {'cond': 'a', 'ts': 100, 'yes_bid': .4, 'yes_ask': .5, 'no_bid': .5, 'no_ask': .6},
        {'cond': 'b', 'ts': 50, 'yes_bid': .2, 'yes_ask': .3, 'no_bid': .7, 'no_ask': .8},
        {'cond': 'a', 'ts': 200, 'yes_bid': .6, 'yes_ask': .7, 'no_bid': .3, 'no_ask': .4},
    ]
    out = tsm.snapshot_latest(books, cutoff=150, max_age=60)
    assert out['a']['ts'] == 100
    assert out['b'] is None  # 100 seconds old, older than max_age


def test_snapshot_latest_tombstone_clears_book():
    books = [
        {'cond': 'a', 'ts': 100, 'yes_bid': .4, 'yes_ask': .5, 'no_bid': .5, 'no_ask': .6},
        {'cond': 'a', 'ts': 120, 'empty': True},
    ]
    assert tsm.snapshot_latest(books, cutoff=130, max_age=60)['a'] is None


def test_window_metrics_exact_and_iou():
    assert tsm.window_metrics({'a', 'b'}, {'a', 'b'}) == (True, 1.0, 1.0)
    exact, iou, overlap = tsm.window_metrics({'a', 'b', 'c'}, {'b', 'c', 'd'})
    assert exact is False
    assert iou == pytest.approx(2 / 4)
    assert overlap == pytest.approx(2 / 3)


def test_stream_snapshots_is_causal_for_events_with_different_cutoffs():
    books = [
        {'cond': 'a', 'ts': 10, 'yes_bid': .1, 'yes_ask': .2, 'no_bid': .8, 'no_ask': .9},
        {'cond': 'b', 'ts': 10, 'yes_bid': .3, 'yes_ask': .4, 'no_bid': .6, 'no_ask': .7},
        {'cond': 'a', 'ts': 30, 'yes_bid': .5, 'yes_ask': .6, 'no_bid': .4, 'no_ask': .5},
    ]
    events = {'early': 20.0, 'late': 30.0}
    conds = {'early': ['a', 'b'], 'late': ['a', 'b']}
    out = tsm.stream_snapshots(books, events, conds, max_age=100.0)
    assert out['early']['a']['ts'] == 10
    assert out['late']['a']['ts'] == 30


def test_analyze_selection_reports_exact_topk_and_contiguity():
    meta = {
        'e1': {'markets': [
            {'idx': 0, 'conditionId': 'a', 'title': '0'},
            {'idx': 1, 'conditionId': 'b', 'title': '1'},
            {'idx': 2, 'conditionId': 'c', 'title': '2'},
            {'idx': 3, 'conditionId': 'd', 'title': '3'},
            {'idx': 4, 'conditionId': 'e', 'title': '4'},
        ]},
    }
    snapshots = {'e1': {
        'a': {'yes_bid': .01, 'yes_ask': .03},
        'b': {'yes_bid': .10, 'yes_ask': .12},
        'c': {'yes_bid': .30, 'yes_ask': .32},
        'd': {'yes_bid': .10, 'yes_ask': .12},
        'e': {'yes_bid': .01, 'yes_ask': .03},
    }}
    target_rows = [
        {'event': 'e1', 'cond': 'b', 'first_ts': 100},
        {'event': 'e1', 'cond': 'c', 'first_ts': 100},
        {'event': 'e1', 'cond': 'd', 'first_ts': 100},
    ]
    out = tsm.analyze_selection(meta, snapshots, target_rows, min_coverage=1.0)
    assert out['events'] == 1
    assert out['target_contiguous_rate'] == 1.0
    assert out['topk_exact_rate'] == 1.0
    assert out['topk_mean_iou'] == 1.0


def test_load_event_metadata_accepts_events_envelope(tmp_path):
    path = tmp_path / 'meta.json'
    path.write_text(
        '{"events": {"e1": {"markets": [{"idx": 0, "conditionId": "a"}]}}}',
        encoding='utf-8')
    out = tsm.load_event_metadata([path])
    assert set(out) == {'e1'}
    assert out['e1']['markets'][0]['conditionId'] == 'a'


def test_run_writes_causal_selection_result(tmp_path):
    meta = tmp_path / 'meta.json'
    meta.write_text(
        '{"events": {"e1": {"markets": ['
        '{"idx":0,"conditionId":"a"},{"idx":1,"conditionId":"b"},'
        '{"idx":2,"conditionId":"c"}]}}}', encoding='utf-8')
    target = tmp_path / 'target.json'
    target.write_text(
        '{"rows": ['
        '{"event":"e1","cond":"a","first_ts":100},'
        '{"event":"e1","cond":"b","first_ts":100}]}', encoding='utf-8')
    books = tmp_path / 'books.jsonl'
    books.write_text(
        '{"cond":"a","ts":90,"yes_bid":0.1,"yes_ask":0.2,"no_bid":0.8,"no_ask":0.9}\n'
        '{"cond":"b","ts":90,"yes_bid":0.3,"yes_ask":0.4,"no_bid":0.6,"no_ask":0.7}\n'
        '{"cond":"c","ts":90,"yes_bid":0.01,"yes_ask":0.02,"no_bid":0.98,"no_ask":0.99}\n'
        '{"cond":"a","ts":110,"yes_bid":0.9,"yes_ask":0.91,"no_bid":0.09,"no_ask":0.1}\n',
        encoding='utf-8')
    out_json = tmp_path / 'out.json'
    out_md = tmp_path / 'out.md'
    result = tsm.run(
        metadata_paths=[meta], target_rows_path=target,
        books_path=books, empty_path=tmp_path / 'empty.jsonl',
        output_json=out_json, output_markdown=out_md,
        max_age=30.0, min_coverage=1.0)
    assert result['events'] == 1
    assert result['topk_exact_rate'] == 1.0
    assert out_json.exists() and out_md.exists()
    assert 'Top-k' in out_md.read_text(encoding='utf-8')


def test_analyze_selection_records_target_probability_mass():
    meta = {'e1': {'markets': [
        {'idx': 0, 'conditionId': 'a'}, {'idx': 1, 'conditionId': 'b'},
        {'idx': 2, 'conditionId': 'c'}]}}
    snapshots = {'e1': {
        'a': {'yes_bid': .19, 'yes_ask': .21},
        'b': {'yes_bid': .29, 'yes_ask': .31},
        'c': {'yes_bid': .49, 'yes_ask': .51},
    }}
    rows = [
        {'event': 'e1', 'cond': 'a', 'first_ts': 1},
        {'event': 'e1', 'cond': 'b', 'first_ts': 1},
    ]
    out = tsm.analyze_selection(meta, snapshots, rows, min_coverage=1.0)
    row = out['rows'][0]
    assert row['target_yes_mass'] == pytest.approx(0.5)
    assert row['total_yes_mass'] == pytest.approx(1.0)
    assert row['target_mass_fraction'] == pytest.approx(0.5)


def test_analyze_selection_reports_probability_mass_thresholds():
    meta = {'e1': {'markets': [
        {'idx': 0, 'conditionId': 'a'}, {'idx': 1, 'conditionId': 'b'},
        {'idx': 2, 'conditionId': 'c'}]}}
    snapshots = {'e1': {
        'a': {'yes_bid': .01, 'yes_ask': .03},
        'b': {'yes_bid': .29, 'yes_ask': .31},
        'c': {'yes_bid': .68, 'yes_ask': .70},
    }}
    rows = [
        {'event': 'e1', 'cond': 'b', 'first_ts': 1},
        {'event': 'e1', 'cond': 'c', 'first_ts': 1},
    ]
    out = tsm.analyze_selection(meta, snapshots, rows, min_coverage=1.0)
    assert out['mass95']['events'] == 1
    assert out['mass95']['exact_rate'] == 1.0


def test_mass_threshold_window_chooses_smallest_k_covering_fraction():
    conds = ['a', 'b', 'c', 'd']
    mids = {'a': .01, 'b': .04, 'c': .70, 'd': .25}
    assert tsm.mass_threshold_window(conds, mids, .95, 2, 3) == ['c', 'd']
    assert tsm.mass_threshold_window(conds, mids, .99, 2, 3) == ['b', 'c', 'd']


def test_analyze_selection_records_causal_k_features():
    meta = {'e1': {'markets': [
        {'idx': 0, 'conditionId': 'a'}, {'idx': 1, 'conditionId': 'b'},
        {'idx': 2, 'conditionId': 'c'}, {'idx': 3, 'conditionId': 'd'},
        {'idx': 4, 'conditionId': 'e'}]}}
    snapshots = {'e1': {
        'a': {'yes_bid': .04, 'yes_ask': .06},
        'b': {'yes_bid': .09, 'yes_ask': .11},
        'c': {'yes_bid': .14, 'yes_ask': .16},
        'd': {'yes_bid': .19, 'yes_ask': .21},
        'e': {'yes_bid': .49, 'yes_ask': .51},
    }}
    rows = [
        {'event': 'e1', 'cond': 'c', 'first_ts': 1},
        {'event': 'e1', 'cond': 'd', 'first_ts': 1},
        {'event': 'e1', 'cond': 'e', 'first_ts': 1},
    ]
    out = tsm.analyze_selection(meta, snapshots, rows, min_coverage=1.0)
    row = out['rows'][0]
    assert row['bucket_count'] == 5
    assert row['available_count'] == 5
    assert row['max_mid'] == pytest.approx(0.5)
    assert row['mass_top3'] == pytest.approx(0.85)
    assert row['n_mid_ge_0_10'] == 4
    assert row['top_mid_gap'] == pytest.approx(0.3)


def test_analyze_selection_records_mid_vector_for_predicted_k_replay():
    meta = {'e1': {'markets': [
        {'idx': 0, 'conditionId': 'a'}, {'idx': 1, 'conditionId': 'b'},
        {'idx': 2, 'conditionId': 'c'}]}}
    snapshots = {'e1': {
        'a': {'yes_bid': .1, 'yes_ask': .2},
        'b': {'yes_bid': .3, 'yes_ask': .4},
        'c': {'yes_bid': .5, 'yes_ask': .6},
    }}
    rows = [
        {'event': 'e1', 'cond': 'a', 'first_ts': 1},
        {'event': 'e1', 'cond': 'b', 'first_ts': 1},
    ]
    out = tsm.analyze_selection(meta, snapshots, rows, min_coverage=1.0)
    mids = out['rows'][0]['mids']
    assert mids['a'] == pytest.approx(.15)
    assert mids['b'] == pytest.approx(.35)
    assert mids['c'] == pytest.approx(.55)
