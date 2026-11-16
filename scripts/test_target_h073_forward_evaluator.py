import math

import pytest

import target_h073_forward_evaluator as ev


def _buy(ts, cond, size=5, side='YES', tx='0x1', event='highest-temperature-in-city-on-november-16-2026'):
    return {
        'timestamp': ts,
        'type': 'TRADE',
        'side': 'BUY',
        'outcome': side,
        'conditionId': cond,
        'size': size,
        'price': 0.5,
        'transactionHash': tx,
        'eventSlug': event,
        'proxyWallet': '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d',
    }


def test_selection_metrics_compare_first_30m_and_first_timestamp_sets_to_final_buys():
    rows = [
        _buy(100, 'b', tx='0x1'),
        _buy(100, 'c', size=2, tx='0x2'),
        _buy(1_300, 'd', tx='0x3'),
        _buy(3_800, 'e', tx='0x4'),
    ]
    out = ev.selection_metrics(rows, ladder=['a', 'b', 'c', 'd', 'e'], first_window_seconds=1_800)
    assert out['first_ts'] == 100
    assert out['final_buy_conditions'] == ['b', 'c', 'd', 'e']
    assert out['first_30m_conditions'] == ['b', 'c', 'd']
    assert out['first_timestamp_conditions'] == ['b', 'c']
    assert out['exact_first30'] is False
    assert out['iou_first30'] == pytest.approx(0.75)
    assert out['target_coverage_first30'] == pytest.approx(0.75)
    assert out['exact_first_timestamp'] is False
    assert out['iou_first_timestamp'] == pytest.approx(0.5)
    assert out['post_30m_additions'] == [
        {'condition': 'e', 'first_ts': 3_800, 'delay_seconds': 3_700}
    ]
    assert out['final_k'] == 4
    assert out['final_contiguous'] is True


def test_first_leg_reports_row_and_same_timestamp_aggregate_size_and_timing():
    rows = [
        _buy(10_000, 'b', size=4, side='NO', tx='0x2'),
        _buy(10_000, 'c', size=3, side='NO', tx='0x3'),
        _buy(10_001, 'b', size=99, side='NO', tx='0x4'),
    ]
    out = ev.first_leg_metrics(rows, event_end_ts=10_000 + 36 * 3600)
    assert out['first_condition'] == 'b'
    assert out['first_row_size'] == pytest.approx(4.0)
    assert out['same_timestamp_size'] == pytest.approx(7.0)
    assert out['timing_hours'] == pytest.approx(36.0)
    assert out['in_24_48h'] is True
    assert out['observed_side'] == 'NO'
    assert out['side_status'] == 'DATA_BLOCKED'


def test_adjacent_expansion_predicts_highest_mid_among_current_interval_neighbors():
    out = ev.score_adjacent_step(
        ['a', 'b', 'c', 'd'], selected=['b'],
        observed_new='c', mids={'a': 0.20, 'c': 0.40, 'd': 0.80})
    assert out['adjacent_candidates'] == ['a', 'c']
    assert out['predicted'] == 'c'
    assert out['correct'] is True
    assert out['random_expected_accuracy'] == pytest.approx(0.5)

    miss = ev.score_adjacent_step(
        ['a', 'b', 'c', 'd'], selected=['b'],
        observed_new='d', mids={'a': 0.20, 'c': 0.40})
    assert miss['correct'] is False
    assert miss['reason'] == 'OBSERVED_NOT_ADJACENT'


def test_book_mid_requires_two_sided_valid_quote():
    assert ev.book_mid({'best_bid': '0.20', 'best_ask': '0.30'}) == pytest.approx(0.25)
    assert ev.book_mid({'best_bid': '0.40', 'best_ask': '0.30'}) is None
    assert ev.book_mid({'best_bid': None, 'best_ask': '0.30'}) is None


def _row(ts, typ, cond='', size=0, side='', outcome='', tx='0x1'):
    return {
        'timestamp': ts, 'type': typ, 'conditionId': cond, 'size': size,
        'side': side, 'outcome': outcome, 'transactionHash': tx,
        'eventSlug': 'highest-temperature-in-city-on-november-16-2026',
    }


def test_inventory_path_applies_merge_and_decoded_conversion_before_redeem_terminal():
    rows = [
        _row(1, 'TRADE', 'a', 5, 'BUY', 'No', '0x1'),
        _row(2, 'TRADE', 'a', 2, 'BUY', 'Yes', '0x2'),
        _row(3, 'MERGE', 'a', 2, tx='0x3'),
        _row(4, 'TRADE', 'b', 3, 'BUY', 'No', '0x4'),
        _row(5, 'CONVERSION', size=3, tx='0xc'),
        _row(6, 'REDEEM', 'c', 3, outcome='Yes', tx='0x6'),
    ]
    out = ev.inventory_path(
        rows,
        markets=[{'idx': 0, 'conditionId': 'a'}, {'idx': 1, 'conditionId': 'b'},
                 {'idx': 2, 'conditionId': 'c'}],
        conversions=[{'tx': '0xc', 'bits': [0, 1], 'amount': 3.0}],
    )
    assert out['first_redeem_ts'] == 6
    assert out['boundary_clean'] is True
    assert out['inventory_complete'] is True
    assert out['conversion_count'] == 1
    assert out['merge_count'] == 1
    assert out['final_inventory']['yes'] == {'c': pytest.approx(3.0)}
    assert out['final_inventory']['no'] == {}
    assert out['final_net_side'] == 'YES'
    assert out['merge_residuals'][0]['condition'] == 'a'
    assert out['merge_residuals'][0]['unmatched_no'] == pytest.approx(3.0)


def test_inventory_path_fails_closed_on_same_second_redeem_or_missing_conversion():
    same_second = ev.inventory_path(
        [_row(10, 'REDEEM', 'a', 2, outcome='Yes', tx='0x1'),
         _row(10, 'TRADE', 'a', 1, 'BUY', 'Yes', '0x2')],
        markets=[{'idx': 0, 'conditionId': 'a'}], conversions=[])
    assert same_second['boundary_clean'] is False
    assert same_second['inventory_complete'] is False
    assert same_second['same_second_nonredeem_count'] == 1

    missing = ev.inventory_path(
        [_row(20, 'TRADE', 'a', 2, 'BUY', 'No', '0x3'),
         _row(21, 'CONVERSION', size=2, tx='0xbad')],
        markets=[{'idx': 0, 'conditionId': 'a'}], conversions=[])
    assert missing['inventory_complete'] is False
    assert missing['missing_conversion_txs'] == ['0xbad']
    assert missing['final_net_side'] is None


def _window(floor, end, status='COMPLETE'):
    return {
        'label': 'FORWARD', 'status': status, 'floor': floor, 'end': end,
        'receipt': {'schema_version': 6, 'complete': True, 'published': True,
                    'cap_hit': False, 'errors': [],
                    'cross_page_duplicate_count': 0,
                    'next_offset_proof': 'cursor_exhausted',
                    'floor': floor, 'end': end},
    }


def test_forward_coverage_requires_complete_contiguous_windows_from_frozen_start():
    ok = ev.validate_forward_coverage([_window(100, 110), _window(110, 120)], start_ts=100, required_end_ts=120)
    assert ok['status'] == 'COMPLETE'
    assert ok['covered_end_ts'] == 120
    assert ok['gaps'] == []

    gap = ev.validate_forward_coverage([_window(100, 105), _window(106, 110)], start_ts=100, required_end_ts=110)
    assert gap['status'] == 'DATA_INCOMPLETE'
    assert gap['gaps'] == [{'start_ts': 105, 'end_ts': 106}]


def test_forward_coverage_remains_complete_after_a_failed_retried_attempt():
    failed = _window(100, 120, status='DATA_INCOMPLETE')
    failed['receipt'] = dict(failed['receipt'], complete=False)
    out = ev.validate_forward_coverage(
        [failed, _window(100, 120)], start_ts=100, required_end_ts=120)
    assert out['status'] == 'COMPLETE'
    assert out['failed_attempts_retained'] == 1
    assert out['gaps'] == []


def test_forward_coverage_counts_a_failed_attempt_outside_the_frozen_range():
    failed = _window(90, 95, status='DATA_INCOMPLETE')
    failed['receipt'] = dict(failed['receipt'], complete=False)
    out = ev.validate_forward_coverage(
        [failed, _window(100, 120)], start_ts=100, required_end_ts=120)
    assert out['status'] == 'COMPLETE'
    assert out['failed_attempts_retained'] == 1
    assert out['out_of_range_complete_windows'] == 0


def test_load_window_rows_requires_a_data_hash(tmp_path):
    path = tmp_path / 'window.jsonl'
    path.write_text('', encoding='utf-8')
    record = _window(100, 120)
    record['label'] = 'FORWARD'
    record['data_path'] = path.name
    rows, accepted, failures = ev._load_window_rows(
        [record], base_dir=tmp_path, labels={'FORWARD'})
    assert rows == []
    assert accepted == []
    assert failures[0]['reason'] == 'DATA_HASH_INVALID'


def test_load_window_rows_rejects_absolute_parent_and_symlink_escape(tmp_path):
    import hashlib
    import json
    import os

    outside = tmp_path.parent / 'outside-window.jsonl'
    outside.write_text(json.dumps(_buy(100, 'a')) + '\n', encoding='utf-8')
    digest = hashlib.sha256(outside.read_bytes()).hexdigest()

    base = tmp_path / 'artifact'
    base.mkdir()
    symlink = base / 'linked.jsonl'
    try:
        symlink.symlink_to(outside)
    except OSError:
        symlink = None

    paths = [str(outside), '../outside-window.jsonl']
    if symlink is not None:
        paths.append(symlink.name)
    for index, data_path in enumerate(paths):
        record = _window(100, 120)
        record['label'] = 'FORWARD'
        record['data_path'] = data_path
        record['data_sha256'] = digest
        rows, accepted, failures = ev._load_window_rows(
            [record], base_dir=base, labels={'FORWARD'})
        assert rows == [], index
        assert accepted == [], index
        assert failures[0]['reason'] == 'DATA_PATH_UNSAFE', index


def test_load_window_rows_rejects_malformed_json_even_with_valid_hash(
        tmp_path):
    import hashlib
    path = tmp_path / 'window.jsonl'
    path.write_text('{"timestamp": 100, broken\n', encoding='utf-8')
    record = _window(100, 120)
    record['label'] = 'FORWARD'
    record['data_path'] = path.name
    record['data_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    rows, accepted, failures = ev._load_window_rows(
        [record], base_dir=tmp_path, labels={'FORWARD'})
    assert rows == []
    assert accepted == []
    assert failures[0]['reason'] == 'DATA_JSON_INVALID'


def test_load_universe_history_rejects_absolute_and_parent_page_paths(tmp_path):
    import hashlib
    import json

    outside = tmp_path.parent / 'outside-universe.json'
    payload = [{
        'slug': 'highest-temperature-in-city-on-november-16-2026',
        'endDate': '2026-11-16T12:00:00Z',
        'markets': [],
    }]
    outside.write_text(json.dumps(payload), encoding='utf-8')
    digest = hashlib.sha256(outside.read_bytes()).hexdigest()

    base = tmp_path / 'artifact'
    base.mkdir()
    for index, raw_path in enumerate([str(outside), '../outside-universe.json']):
        (base / 'UNIVERSE_SNAPSHOTS.jsonl').write_text(json.dumps({
            'status': 'COMPLETE', 'snapshot_ts': 100,
            'pages': [{'raw_path': raw_path, 'raw_sha256': digest}],
        }) + '\n', encoding='utf-8')
        assert ev.load_universe_history(base) == {}, index


def test_inventory_path_rejects_fractional_conversion_bits():
    rows = [
        _row(1, 'TRADE', 'a', 5, 'BUY', 'No', '0x1'),
        _row(1, 'TRADE', 'b', 5, 'BUY', 'No', '0x2'),
        _row(2, 'CONVERSION', size=5, tx='0xc'),
    ]
    out = ev.inventory_path(
        rows,
        markets=[{'idx': 0, 'conditionId': 'a'},
                 {'idx': 1, 'conditionId': 'b'},
                 {'idx': 2, 'conditionId': 'c'}],
        conversions=[{'tx': '0xc', 'bits': [0.5, 1], 'amount': 5.0}],
    )
    assert out['inventory_complete'] is False
    assert out['final_net_side'] is None


def test_inventory_path_rejects_conversion_with_fewer_than_two_bits():
    rows = [
        _row(1, 'TRADE', 'a', 5, 'BUY', 'No', '0x1'),
        _row(2, 'CONVERSION', size=5, tx='0xc'),
    ]
    out = ev.inventory_path(
        rows,
        markets=[{'idx': 0, 'conditionId': 'a'},
                 {'idx': 1, 'conditionId': 'b'},
                 {'idx': 2, 'conditionId': 'c'}],
        conversions=[{'tx': '0xc', 'bits': [0], 'amount': 5.0}],
    )
    assert out['inventory_complete'] is False
    assert out['final_net_side'] is None


def test_parse_event_metadata_sorts_full_ladder_and_maps_yes_no_tokens():
    event = {
        'slug': 'highest-temperature-in-city-on-november-16-2026',
        'endDate': '2026-11-16T12:00:00Z',
        'markets': [
            {'groupItemThreshold': '1', 'groupItemTitle': '11C', 'conditionId': 'b',
             'clobTokenIds': '["yes-b","no-b"]'},
            {'groupItemThreshold': '0', 'groupItemTitle': '10C', 'conditionId': 'a',
             'clobTokenIds': '["yes-a","no-a"]'},
        ],
    }
    out = ev.parse_event_metadata([event], snapshot_ts=50)
    meta = out[event['slug']]
    assert [row['conditionId'] for row in meta['markets']] == ['a', 'b']
    assert meta['markets'][0]['yes_token'] == 'yes-a'
    assert meta['markets'][0]['no_token'] == 'no-a'
    assert meta['first_seen_ts'] == 50
    assert meta['end_ts'] == 1_794_830_400


def test_latest_mid_at_rejects_stale_or_future_book_values():
    series = [(100, 0.20), (200, 0.30)]
    assert ev.latest_mid_at(series, cutoff=250, max_age=100) == pytest.approx(0.30)
    assert ev.latest_mid_at(series, cutoff=350, max_age=100) is None
    assert ev.latest_mid_at(series, cutoff=150, max_age=100) == pytest.approx(0.20)


def test_selection_summary_reports_constant_k4_and_first_timestamp_baselines():
    metrics = [
        {'final_k': 3, 'exact_first30': False, 'iou_first30': 0.5,
         'target_coverage_first30': 0.5, 'exact_first_timestamp': False,
         'iou_first_timestamp': 0.5, 'target_coverage_first_timestamp': 0.5,
         'post_30m_additions': [{'condition': 'c', 'first_ts': 3, 'delay_seconds': 2}],
         'final_contiguous': True, 'first_30m_conditions': ['a'],
         'final_buy_conditions': ['a', 'b', 'c'], 'first_timestamp_conditions': ['a']},
        {'final_k': 4, 'exact_first30': True, 'iou_first30': 1.0,
         'target_coverage_first30': 1.0, 'exact_first_timestamp': True,
         'iou_first_timestamp': 1.0, 'target_coverage_first_timestamp': 1.0,
         'post_30m_additions': [], 'final_contiguous': False,
         'first_30m_conditions': ['a', 'b', 'c', 'd'],
         'final_buy_conditions': ['a', 'b', 'c', 'd'], 'first_timestamp_conditions': ['a', 'b', 'c', 'd']},
    ]
    out = ev.summarize_selection(metrics)
    assert out['events'] == 2
    assert out['final_k_distribution'] == {'3': 1, '4': 1}
    assert out['constant_k4_k_accuracy'] == pytest.approx(0.5)
    assert out['constant_k4_k_mae'] == pytest.approx(0.5)
    assert out['first30_exact_rate'] == pytest.approx(0.5)
    assert out['first30_mean_iou'] == pytest.approx(0.75)
    assert out['first30_k_accuracy'] == pytest.approx(0.5)
    assert out['post_30m_additions'] == 1
    assert out['final_contiguous_rate'] == pytest.approx(0.5)


def test_first_leg_summary_marks_side_data_blocked_and_scores_size_timing_gates():
    rows = [
        {'first_row_size': 5, 'same_timestamp_size': 5, 'timing_hours': 37,
         'in_24_48h': True, 'observed_side': 'NO'},
        {'first_row_size': 6, 'same_timestamp_size': 6, 'timing_hours': 30,
         'in_24_48h': True, 'observed_side': 'NO'},
    ]
    out = ev.summarize_first_leg(rows)
    assert out['events'] == 2
    assert out['median_first_row_size'] == pytest.approx(5.5)
    assert out['median_timing_hours'] == pytest.approx(33.5)
    assert out['in_24_48h_rate'] == pytest.approx(1.0)
    assert out['observed_side_distribution'] == {'NO': 2}
    assert out['side_status'] == 'DATA_BLOCKED'
    assert out['sample_gate_passed'] is False


def test_expansion_summary_scores_only_book_observed_single_condition_steps():
    steps = [
        {'correct': True, 'random_expected_accuracy': 0.5, 'reason': None},
        {'correct': False, 'random_expected_accuracy': 0.5, 'reason': None},
        {'correct': None, 'random_expected_accuracy': None, 'reason': 'BOOK_MISSING'},
    ]
    out = ev.summarize_expansion(steps)
    assert out['attempted_steps'] == 3
    assert out['scorable_steps'] == 2
    assert out['correct'] == 1
    assert out['accuracy'] == pytest.approx(0.5)
    assert out['random_expected_accuracy'] == pytest.approx(0.5)
    assert out['reasons'] == {'BOOK_MISSING': 1}
    assert out['gate_pass'] is False


def test_inventory_summary_measures_pre_redeem_terminal_net_yes_prediction():
    rows = [
        {'inventory_complete': True, 'boundary_clean': True, 'final_net_side': 'YES',
         'first_redeem_ts': 10, 'final_inventory': {'yes': {'a': 1}, 'no': {}},
         'missing_conversion_txs': []},
        {'inventory_complete': True, 'boundary_clean': True, 'final_net_side': 'NO',
         'first_redeem_ts': 20, 'final_inventory': {'yes': {}, 'no': {'a': 1}},
         'missing_conversion_txs': []},
        {'inventory_complete': False, 'boundary_clean': False, 'final_net_side': None,
         'first_redeem_ts': 30, 'final_inventory': {'yes': {}, 'no': {}},
         'missing_conversion_txs': ['0xbad']},
    ]
    out = ev.summarize_inventory(rows)
    assert out['events'] == 3
    assert out['clean_complete_events'] == 2
    assert out['final_net_side_distribution'] == {'NO': 1, 'YES': 1}
    assert out['final_yes_rate'] == pytest.approx(0.5)
    assert out['missing_conversion_transactions'] == 1
    assert out['sample_gate_passed'] is False
    assert out['gate_pass'] is False


def _weather_event(slug, start_ts, end_ts=100_000):
    return {
        'event': slug, 'first_seen_ts': start_ts, 'end_ts': end_ts,
        'markets': [
            {'idx': 0, 'conditionId': 'a', 'title': 'a', 'yes_token': 'yes-a', 'no_token': 'no-a'},
            {'idx': 1, 'conditionId': 'b', 'title': 'b', 'yes_token': 'yes-b', 'no_token': 'no-b'},
            {'idx': 2, 'conditionId': 'c', 'title': 'c', 'yes_token': 'yes-c', 'no_token': 'no-c'},
            {'idx': 3, 'conditionId': 'd', 'title': 'd', 'yes_token': 'yes-d', 'no_token': 'no-d'},
        ],
    }


def test_evaluate_sample_uses_clean_lookback_cohort_and_causal_books():
    event1 = 'highest-temperature-in-city-on-november-16-2026'
    event2 = 'lowest-temperature-in-other-on-november-16-2026'
    forward = [
        {**_buy(1_000, 'a', tx='0x1', event=event1)},
        {**_buy(1_000, 'b', tx='0x2', event=event1)},
        {**_buy(1_060, 'c', tx='0x3', event=event1)},
        {**_buy(1_100, 'a', tx='0x4', event=event2)},
        {**_buy(1_101, 'b', tx='0x5', event=event2)},
    ]
    prior = [_buy(500, 'a', side='NO', tx='0x0', event=event2)]
    books = []
    for cond, token in [('a', 'yes-a'), ('b', 'yes-b'), ('c', 'yes-c'), ('d', 'yes-d')]:
        books.append({'snapshot_ts': 900, 'received_ts': 900,
                      'book': {'asset_id': token, 'best_bid': '0.10',
                               'best_ask': '0.20', 'condition_id': cond}})
    out = ev.evaluate_sample(
        forward_rows=forward, lookback_rows=prior,
        event_metadata={event1: _weather_event(event1, 800),
                        event2: _weather_event(event2, 800)},
        book_rows=books, conversions=[], start_ts=1_000, end_ts=200_000,
        max_book_age_seconds=1_800, first_window_seconds=1_800,
        lookback_status='COMPLETE')
    assert out['cohort']['candidate_events'] == 2
    assert out['cohort']['clean_lookback_events'] == 1
    assert out['cohort']['prior_inventory_excluded_events'] == 1
    assert out['exact_k']['events'] == 1
    assert out['first_leg']['events'] == 1
    assert out['inventory']['events'] == 1
    assert out['events'][0]['event'] == event1
    assert out['events'][0]['constant_k4_match']['candidate'] is not None
    assert out['side_status'] == 'DATA_BLOCKED'
    assert out['maker_queue_status'] == 'DATA_BLOCKED'
    assert out['production'] == 'NO-GO'


def test_run_writes_evaluation_artifacts_from_complete_frozen_windows(tmp_path):
    import datetime as dt
    import hashlib
    import json
    from pathlib import Path

    def dump_json(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding='utf-8')

    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    artifact = tmp_path / 'artifact'
    artifact.mkdir()
    event_slug = 'highest-temperature-in-city-on-november-16-2026'
    event_end = dt.datetime.fromtimestamp(100_000, dt.timezone.utc).isoformat().replace('+00:00', 'Z')
    event = {
        'slug': event_slug, 'endDate': event_end,
        'markets': [
            {'groupItemThreshold': str(i), 'groupItemTitle': name,
             'conditionId': cond, 'clobTokenIds': json.dumps([f'yes-{cond}', f'no-{cond}'])}
            for i, (cond, name) in enumerate([('a', 'a'), ('b', 'b'), ('c', 'c'), ('d', 'd')])
        ],
    }
    page = artifact / 'raw' / 'universe' / 'page0.json'
    dump_json(page, [event])
    universe_record = {
        'status': 'COMPLETE', 'snapshot_ts': 900,
        'pages': [{'raw_path': 'raw/universe/page0.json', 'raw_sha256': sha(page)}],
    }
    (artifact / 'UNIVERSE_SNAPSHOTS.jsonl').write_text(
        json.dumps(universe_record) + '\n', encoding='utf-8')

    boot = artifact / 'raw' / 'boot.jsonl'
    boot.write_text('', encoding='utf-8')
    forward = artifact / 'raw' / 'forward.jsonl'
    forward.write_text(''.join(json.dumps(row) + '\n' for row in [
        _buy(1_000, 'a', tx='0x1', event=event_slug),
        _buy(1_000, 'b', tx='0x2', event=event_slug),
        _buy(1_060, 'c', tx='0x3', event=event_slug),
    ]), encoding='utf-8')

    def window(path, label, floor, end):
        return {
            'label': label, 'status': 'COMPLETE', 'floor': floor, 'end': end,
            'data_path': str(path.relative_to(artifact)), 'data_sha256': sha(path),
            'receipt': {'complete': True, 'published': True, 'cap_hit': False,
                        'errors': [], 'cross_page_duplicate_count': 0,
                        'floor': floor, 'end': end},
        }
    failed_forward = window(forward, 'FORWARD', 1_000, 200_000)
    failed_forward['status'] = 'DATA_INCOMPLETE'
    failed_forward['receipt'] = dict(failed_forward['receipt'], complete=False)
    failed_boot = window(boot, 'BOOT', 900, 1_000)
    failed_boot['status'] = 'DATA_INCOMPLETE'
    failed_boot['receipt'] = dict(failed_boot['receipt'], complete=False)
    (artifact / 'ACTIVITY_WINDOWS.jsonl').write_text(
        json.dumps(failed_boot) + '\n'
        + json.dumps(window(boot, 'BOOT', 900, 1_000)) + '\n'
        + json.dumps(failed_forward) + '\n'
        + json.dumps(window(forward, 'FORWARD', 1_000, 200_000)) + '\n',
        encoding='utf-8')

    books = artifact / 'BOOK_SNAPSHOTS.jsonl'
    books.write_text(''.join(json.dumps({
        'snapshot_ts': 900, 'received_ts': 900,
        'book': {'asset_id': f'yes-{cond}', 'condition_id': cond,
                 'best_bid': '0.10', 'best_ask': '0.20'},
    }) + '\n' for cond in ['a', 'b', 'c', 'd']), encoding='utf-8')
    (artifact / 'BOOK_SNAPSHOT_ATTEMPTS.jsonl').write_text(json.dumps({
        'status': 'COMPLETE', 'requested': 4, 'returned': 4, 'missing': [],
        'snapshot_ts': 900,
    }) + '\n', encoding='utf-8')

    prior = tmp_path / 'stage_cj.jsonl'
    prior.write_text('', encoding='utf-8')
    dump_json(artifact / 'PREREG.json', {
        'inputs': {'stage_cj_activity': {'sha256': sha(prior)}},
    })
    evaluator_prereg = tmp_path / 'evaluator_prereg.json'
    dump_json(evaluator_prereg, {
        'frozen_code': {
            'evaluator': {'path': 'scripts/target_h073_forward_evaluator.py',
                          'sha256': sha(Path(ev.__file__))},
            'evaluator_test': {'path': 'scripts/test_target_h073_forward_evaluator.py',
                               'sha256': sha(Path(__file__))},
            'conversion_decoder': {'path': 'scripts/target_conversions.py',
                                   'sha256': sha(Path(ev.__file__).with_name('target_conversions.py'))},
            'conversion_decoder_test': {'path': 'scripts/test_target_conversions.py',
                                        'sha256': sha(Path(ev.__file__).with_name('test_target_conversions.py'))},
        },
    })
    out = tmp_path / 'out'
    result = ev.run(
        artifact_dir=artifact, prior_activity_path=prior,
        output_dir=out, conversions_path=None,
        start_ts=1_000, end_ts=200_000, lookback_start_ts=900,
        evaluator_prereg_path=evaluator_prereg)
    assert (out / 'result.json').is_file()
    assert (out / 'README.md').is_file()
    assert (out / 'SHA256SUMS.txt').is_file()
    assert result['data_coverage']['forward']['status'] == 'COMPLETE'
    assert result['data_coverage']['forward']['failures'] == 1
    assert result['data_coverage']['evaluator_code']['code_freeze_match'] is True
    assert result['data_coverage']['lookback']['status'] == 'COMPLETE'
    assert result['data_coverage']['lookback']['failures'] == 1
    assert result['data_coverage']['lookback']['prereg_hash_match'] is True
    assert result['exact_k']['events'] == 1
    assert result['production'] == 'NO-GO'

    no_prereg_out = tmp_path / 'out-no-prereg'
    no_prereg = ev.run(
        artifact_dir=artifact, prior_activity_path=prior,
        output_dir=no_prereg_out, conversions_path=None,
        start_ts=1_000, end_ts=200_000, lookback_start_ts=900)
    assert no_prereg['data_coverage']['evaluator_code']['status'] == 'DATA_BLOCKED'
    assert no_prereg['data_coverage']['evaluator_code']['code_freeze_match'] is False
    assert no_prereg['sample_status'] == 'DATA_INCOMPLETE'
    assert no_prereg['behavior_verdict'] == 'DATA_INCOMPLETE'


def test_evaluator_code_freeze_helper_fails_closed_on_missing_or_mismatched_prereg(tmp_path):
    missing = ev.validate_evaluator_code_freeze(None)
    assert missing['status'] == 'DATA_BLOCKED'
    assert missing['code_freeze_match'] is False
    assert missing['reason'] == 'EVALUATOR_PREREG_REQUIRED'

    import json
    from pathlib import Path

    prereg = tmp_path / 'prereg.json'
    prereg.write_text(json.dumps({'frozen_code': {
        'evaluator': {'path': 'scripts/target_h073_forward_evaluator.py',
                      'sha256': '0' * 64},
    }}), encoding='utf-8')
    mismatch = ev.validate_evaluator_code_freeze(prereg)
    assert mismatch['status'] == 'DATA_INCOMPLETE'
    assert mismatch['code_freeze_match'] is False
    assert {row['role'] for row in mismatch['mismatches']} >= {
        'evaluator', 'evaluator_test', 'conversion_decoder',
        'conversion_decoder_test'}


def test_evaluate_sample_does_not_extend_final_buy_set_after_event_end():
    event = 'highest-temperature-in-city-on-november-16-2026'
    forward = [
        _buy(1_000, 'a', tx='0x1', event=event),
        _buy(1_001, 'b', tx='0x2', event=event),
        _buy(100_001, 'c', tx='0x3', event=event),
    ]
    out = ev.evaluate_sample(
        forward_rows=forward, lookback_rows=[], event_metadata={event: _weather_event(event, 800)},
        book_rows=[], conversions=[], start_ts=1_000, end_ts=200_000,
        max_book_age_seconds=1_800, first_window_seconds=1_800,
        lookback_status='COMPLETE')
    assert out['events'][0]['selection']['final_buy_conditions'] == ['a', 'b']
    assert out['events'][0]['selection']['final_k'] == 2


def test_inventory_path_rejects_conversion_bound_to_another_neg_risk_market():
    rows = [
        _row(1, 'TRADE', 'a', 5, 'BUY', 'No', '0x1'),
        _row(2, 'TRADE', 'b', 5, 'BUY', 'No', '0x2'),
        _row(3, 'CONVERSION', size=5, tx='0xc'),
    ]
    out = ev.inventory_path(
        rows,
        markets=[{'idx': 0, 'conditionId': 'a'},
                 {'idx': 1, 'conditionId': 'b'},
                 {'idx': 2, 'conditionId': 'c'}],
        conversions=[{'tx': '0xc', 'bits': [0, 1], 'amount': 5.0,
                      'event': 'highest-temperature-in-city-on-november-16-2026',
                      'marketId': '0xother'}],
        event_slug='highest-temperature-in-city-on-november-16-2026',
        neg_risk_market_id='0xexpected',
    )
    assert out['inventory_complete'] is False
    assert out['final_net_side'] is None


def test_parse_event_metadata_records_neg_risk_market_id():
    event = {
        'slug': 'highest-temperature-in-city-on-november-16-2026',
        'endDate': '2026-11-16T12:00:00Z',
        'negRiskMarketID': '0xABC',
        'markets': [
            {'groupItemThreshold': '0', 'conditionId': 'a',
             'clobTokenIds': '["yes-a","no-a"]'},
        ],
    }
    out = ev.parse_event_metadata([event], snapshot_ts=50)
    assert out[event['slug']]['neg_risk_market_id'] == '0xabc'


def test_forward_coverage_marks_v5_empty_confirmed_windows_legacy():
    row = _window(100, 110)
    row['receipt'].update({'schema_version': 5,
                           'next_offset_proof': 'empty_confirmed'})
    out = ev.validate_forward_coverage([row], start_ts=100, required_end_ts=110)
    assert out['status'] == 'COMPLETE'
    assert out['terminal_proof_status'] == 'LEGACY_EMPTY_CONFIRMED_UNVERIFIED'
    assert out['legacy_empty_confirmed_windows'] == 1


def test_forward_coverage_accepts_v6_empty_confirmed_windows():
    row = _window(100, 110)
    row['receipt'].update({'schema_version': 6,
                           'next_offset_proof': 'empty_confirmed'})
    out = ev.validate_forward_coverage([row], start_ts=100, required_end_ts=110)
    assert out['status'] == 'COMPLETE'
    assert out['terminal_proof_status'] == 'COMPLETE'
    assert out['server_backed_empty_confirmed_windows'] == 1
