import json

import pytest

import target_fill_copy_backtest as tfc


def _write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows),
                    encoding='utf-8')


def _markets(n=5):
    return [{'idx': i, 'conditionId': chr(ord('a') + i)} for i in range(n)]


def test_load_target_buy_requests_filters_wallet_events_and_delay(tmp_path):
    event = 'highest-temperature-in-testcity-on-october-14-2026'
    ledger = tmp_path / 'ledger.jsonl'
    _write_jsonl(ledger, [{
        'event': event, 'inventoryComplete': True, 'markets': _markets(),
        'balances': {'yes': {}, 'no': {}},
    }])
    activity = tmp_path / 'activity.jsonl'
    common = {'proxyWallet': tfc.TARGET_WALLET, 'eventSlug': event}
    _write_jsonl(activity, [
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
         'conditionId': 'a', 'size': 5, 'price': .8, 'timestamp': 100,
         'transactionHash': '0x1'},
        {**common, 'type': 'MERGE', 'conditionId': 'a', 'size': 5,
         'timestamp': 110, 'transactionHash': '0x2'},
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
         'conditionId': 'a', 'size': 5, 'price': .8, 'timestamp': 100,
         'transactionHash': '0x1'},
        {**common, 'type': 'TRADE', 'side': 'BUY', 'outcome': 'No',
         'conditionId': 'b', 'size': 3, 'price': .7, 'timestamp': 120,
         'transactionHash': '0x3', 'proxyWallet': '0xother'},
    ])
    reqs = tfc.load_target_buy_requests(
        [activity], ledger, start_date='2026-10-14', end_date='2026-10-14',
        delay_seconds=30)
    assert len(reqs) == 1
    assert reqs[0]['cond'] == 'a'
    assert reqs[0]['side'] == 'no'
    assert reqs[0]['target_size'] == pytest.approx(5.0)
    assert reqs[0]['exec_ts'] == pytest.approx(130.0)


def test_load_book_at_requests_uses_latest_causal_book(tmp_path):
    books = tmp_path / 'books.jsonl'
    _write_jsonl(books, [
        {'ts': 10, 'cond': 'a', 'yes_bid': .2, 'yes_ask': .3,
         'yes_bid_sz': 5, 'yes_ask_sz': 5, 'no_bid': .7, 'no_ask': .8,
         'no_bid_sz': 5, 'no_ask_sz': 5},
        {'ts': 20, 'cond': 'a', 'yes_bid': .3, 'yes_ask': .4,
         'yes_bid_sz': 5, 'yes_ask_sz': 5, 'no_bid': .6, 'no_ask': .7,
         'no_bid_sz': 5, 'no_ask_sz': 5},
    ])
    empty = tmp_path / 'books_empty.jsonl'
    empty.write_text('', encoding='utf-8')
    reqs = [
        {'cond': 'a', 'exec_ts': 15},
        {'cond': 'a', 'exec_ts': 25},
        {'cond': 'b', 'exec_ts': 25},
    ]
    out = tfc.load_book_at_requests(
        reqs, books, empty, max_age=30)
    assert out[0]['book']['yes_ask'] == pytest.approx(.3)
    assert out[1]['book']['yes_ask'] == pytest.approx(.4)
    assert out[2]['book'] is None


def test_simulate_event_converts_and_merges_after_copied_buys():
    event = 'e'
    markets = _markets(5)
    reqs = []
    for i, cond in enumerate(['a', 'b', 'c', 'd']):
        reqs.append({
            'event': event, 'cond': cond, 'side': 'no',
            'target_size': 6.0 if cond in {'a', 'b', 'c'} else 5.0,
            'signal_ts': 10 + i,
            'exec_ts': 20 + i,
            'book': {'yes_bid': .2, 'yes_ask': .3, 'yes_bid_sz': 10,
                     'yes_ask_sz': 10, 'no_bid': .7, 'no_ask': .8,
                     'no_bid_sz': 10, 'no_ask_sz': 10},
        })
    out = tfc.simulate_event(
        event, reqs, markets, outcomes={'d': True},
        copy_fraction=1.0, extra_ticks=0, fee_per_share=0.0,
        min_conversion_amount=0.01)
    assert out['fills'] == 4
    assert out['conversion_count'] == 1
    assert out['merge_shares'] == pytest.approx(5.0)
    assert out['net_worst'] == pytest.approx(-0.4)
    assert out['unresolved_shares'] == pytest.approx(6.0)
    assert out['settlement_conditions'] == 2
    assert out['resolved_conditions'] == 1
    assert out['coverage'] == pytest.approx(0.5)


def test_simulate_event_honors_precomputed_maker_fill():
    markets = [{'idx': 0, 'conditionId': 'a'}]
    reqs = [{
        'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 10,
        'signal_ts': 1, 'exec_ts': 2, 'fill_ts': 3,
        'fill_price': .4, 'fill_size': 3,
        'book': {'yes_bid': .3, 'yes_ask': .5, 'yes_bid_sz': 10,
                 'yes_ask_sz': 10},
    }]
    out = tfc.simulate_event(
        'e', reqs, markets, outcomes={'a': True},
        copy_fraction=1.0, extra_ticks=1, fee_per_share=0)
    assert out['fills'] == 1
    assert out['buy_shares'] == pytest.approx(3.0)
    assert out['net_worst'] == pytest.approx(1.8)


def test_simulate_event_does_not_use_maker_fill_before_fill_timestamp():
    markets = [{'idx': 0, 'conditionId': 'a'}]
    book = {
        'yes_bid': .3, 'yes_ask': .5, 'yes_bid_sz': 10, 'yes_ask_sz': 10,
        'no_bid': .5, 'no_ask': .7, 'no_bid_sz': 10, 'no_ask_sz': 10,
    }
    reqs = [
        {
            'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
            'signal_ts': 1, 'exec_ts': 10, 'fill_ts': 100,
            'fill_price': .4, 'fill_size': 5, 'book': book,
        },
        {
            'event': 'e', 'cond': 'a', 'side': 'no', 'target_size': 5,
            'signal_ts': 2, 'exec_ts': 20, 'fill_ts': 50,
            'fill_price': .6, 'fill_size': 5, 'book': book,
        },
    ]
    out = tfc.simulate_event(
        'e', reqs, markets, outcomes={'a': True},
        copy_fraction=1.0, extra_ticks=1, fee_per_share=0)
    assert out['merge_shares'] == pytest.approx(5.0)
    assert out['merges'][0]['ts'] == pytest.approx(100.0)


def test_simulate_event_applies_maker_fill_events_in_print_order():
    markets = [{'idx': 0, 'conditionId': 'a'}]
    book = {
        'yes_bid': .3, 'yes_ask': .5, 'yes_bid_sz': 10, 'yes_ask_sz': 10,
        'no_bid': .5, 'no_ask': .7, 'no_bid_sz': 10, 'no_ask_sz': 10,
    }
    reqs = [
        {
            'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 10,
            'signal_ts': 1, 'exec_ts': 10, 'fill_ts': 100,
            'fill_price': .4, 'fill_size': 10,
            'fill_events': [
                {'ts': 50, 'size': 4, 'channel': 'direct'},
                {'ts': 100, 'size': 6, 'channel': 'direct'},
            ],
            'book': book,
        },
        {
            'event': 'e', 'cond': 'a', 'side': 'no', 'target_size': 6,
            'signal_ts': 2, 'exec_ts': 20, 'fill_ts': 60,
            'fill_price': .6, 'fill_size': 6, 'book': book,
        },
    ]
    out = tfc.simulate_event(
        'e', reqs, markets, outcomes={'a': True},
        copy_fraction=1.0, extra_ticks=1, fee_per_share=0)
    assert out['fills'] == 2
    assert out['fill_events'] == 3
    assert out['merge_shares'] == pytest.approx(6.0)
    assert out['merges'][0]['size'] == pytest.approx(4.0)
    assert out['merges'][0]['ts'] == pytest.approx(60.0)
    assert out['merges'][1]['ts'] == pytest.approx(100.0)


def test_simulate_event_does_not_reuse_taker_depth_for_simultaneous_requests():
    markets = [{'idx': 0, 'conditionId': 'a'}]
    book = {
        'yes_bid': .3, 'yes_ask': .5, 'yes_bid_sz': 10, 'yes_ask_sz': 3,
        'no_bid': .5, 'no_ask': .7, 'no_bid_sz': 10, 'no_ask_sz': 10,
    }
    reqs = [
        {
            'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
            'signal_ts': 1, 'exec_ts': 10, 'book': book,
        },
        {
            'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
            'signal_ts': 2, 'exec_ts': 10, 'book': book,
        },
    ]
    out = tfc.simulate_event(
        'e', reqs, markets, outcomes={'a': True},
        copy_fraction=1.0, extra_ticks=0, fee_per_share=0)
    assert out['fills'] == 1
    assert out['buy_shares'] == pytest.approx(3.0)


def test_simulate_event_shares_taker_depth_across_requests_on_same_book_snapshot():
    markets = [{'idx': 0, 'conditionId': 'a'}]
    book = {
        'yes_bid': .3, 'yes_ask': .5, 'yes_bid_sz': 10, 'yes_ask_sz': 3,
        'no_bid': .5, 'no_ask': .7, 'no_bid_sz': 10, 'no_ask_sz': 10,
    }
    reqs = [
        {
            'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
            'signal_ts': 1, 'exec_ts': 10, 'book': book,
        },
        {
            'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
            'signal_ts': 2, 'exec_ts': 20, 'book': book,
        },
    ]
    out = tfc.simulate_event(
        'e', reqs, markets, outcomes={'a': True},
        copy_fraction=1.0, extra_ticks=0, fee_per_share=0)
    assert out['fills'] == 1
    assert out['buy_shares'] == pytest.approx(3.0)


def test_simulate_event_shares_depth_across_equivalent_deserialized_books():
    markets = [{'idx': 0, 'conditionId': 'a'}]
    book = {
        'ts': 100,
        'yes_bid': .3, 'yes_ask': .5, 'yes_bid_sz': 10, 'yes_ask_sz': 3,
        'no_bid': .5, 'no_ask': .7, 'no_bid_sz': 10, 'no_ask_sz': 10,
    }
    reqs = [
        {
            'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
            'signal_ts': 1, 'exec_ts': 10, 'book': dict(book),
        },
        {
            'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
            'signal_ts': 2, 'exec_ts': 20, 'book': dict(book),
        },
    ]
    out = tfc.simulate_event(
        'e', reqs, markets, outcomes={'a': True},
        copy_fraction=1.0, extra_ticks=0, fee_per_share=0)
    assert out['fills'] == 1
    assert out['buy_shares'] == pytest.approx(3.0)


def test_match_maker_fills_uses_direct_and_complement_prints():
    amap = {'yes-token': ('a', 'yes'), 'no-token': ('a', 'no')}
    prints = [
        {'ts': 110, 'asset': 'no-token', 'side': 'SELL', 'price': .69,
         'size': 2},
        {'ts': 120, 'asset': 'yes-token', 'side': 'BUY', 'price': .31,
         'size': 4},
    ]
    reqs = [{
        'cond': 'a', 'side': 'no', 'target_size': 5, 'exec_ts': 100,
        'book': {'no_bid': .7, 'no_ask': .8, 'tick': .01},
    }]
    out = tfc.match_maker_fills(
        reqs, prints, amap, fill_fraction=1.0, max_wait=300,
        extra_ticks=0)
    assert out[0]['fill_size'] == pytest.approx(5.0)
    assert out[0]['fill_price'] == pytest.approx(.7)
    assert out[0]['fill_ts'] == pytest.approx(120)


def test_match_maker_fills_preserves_each_eligible_print_time():
    amap = {'yes-token': ('a', 'yes'), 'no-token': ('a', 'no')}
    prints = [
        {'ts': 110, 'asset': 'no-token', 'side': 'SELL', 'price': .69,
         'size': 2},
        {'ts': 120, 'asset': 'yes-token', 'side': 'BUY', 'price': .31,
         'size': 4},
    ]
    reqs = [{
        'cond': 'a', 'side': 'no', 'target_size': 5, 'exec_ts': 100,
        'book': {'no_bid': .7, 'no_ask': .8, 'tick': .01},
    }]
    out = tfc.match_maker_fills(
        reqs, prints, amap, fill_fraction=.5, max_wait=300,
        extra_ticks=0)
    assert out[0]['fill_size'] == pytest.approx(3.0)
    assert [event['ts'] for event in out[0]['fill_events']] == [110, 120]
    assert [event['size'] for event in out[0]['fill_events']] == pytest.approx([1.0, 2.0])


def test_match_maker_fills_shares_print_capacity_across_resting_orders():
    amap = {'no-token': ('a', 'no')}
    prints = [{
        'ts': 110, 'asset': 'no-token', 'side': 'SELL', 'price': .69,
        'size': 4,
    }]
    reqs = [
        {
            'cond': 'a', 'side': 'no', 'target_size': 5, 'exec_ts': 100,
            'book': {'no_bid': .7, 'no_ask': .8, 'tick': .01},
        },
        {
            'cond': 'a', 'side': 'no', 'target_size': 5, 'exec_ts': 100,
            'book': {'no_bid': .7, 'no_ask': .8, 'tick': .01},
        },
    ]
    out = tfc.match_maker_fills(
        reqs, prints, amap, fill_fraction=.5, max_wait=300,
        extra_ticks=0)
    assert sum(float(row.get('fill_size') or 0.0) for row in out) == pytest.approx(2.0)
    assert out[0]['fill_size'] == pytest.approx(2.0)
    assert out[1].get('fill_size', 0.0) == pytest.approx(0.0)


def test_match_maker_fills_uses_target_price_quote_override():
    amap = {'no-token': ('a', 'no')}
    prints = [{
        'ts': 110, 'asset': 'no-token', 'side': 'SELL', 'price': .71,
        'size': 5,
    }]
    reqs = [{
        'cond': 'a', 'side': 'no', 'target_size': 5, 'exec_ts': 100,
        'quote_price': .72,
        'book': {'no_bid': .70, 'no_ask': .80, 'tick': .01},
    }]
    out = tfc.match_maker_fills(
        reqs, prints, amap, fill_fraction=1.0, max_wait=300,
        extra_ticks=0)
    assert out[0]['fill_size'] == pytest.approx(5.0)
    assert out[0]['fill_price'] == pytest.approx(.72)


def test_match_maker_fills_rejects_crossing_target_price_quote():
    amap = {'no-token': ('a', 'no')}
    prints = [{
        'ts': 110, 'asset': 'no-token', 'side': 'SELL', 'price': .74,
        'size': 5,
    }]
    reqs = [{
        'cond': 'a', 'side': 'no', 'target_size': 5, 'exec_ts': 100,
        'quote_price': .81,
        'book': {'no_bid': .75, 'no_ask': .80, 'tick': .01},
    }]
    out = tfc.match_maker_fills(
        reqs, prints, amap, fill_fraction=1.0, max_wait=300,
        extra_ticks=0)
    assert out[0].get('fill_size', 0.0) == pytest.approx(0.0)


def test_simulate_event_rejects_adverse_slippage():
    markets = [{'idx': 0, 'conditionId': 'a'}]
    reqs = [{
        'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
        'signal_ts': 1, 'signal_price': .3, 'exec_ts': 2,
        'fill_price': .4, 'fill_size': 5,
        'book': {'yes_bid': .3, 'yes_ask': .5, 'yes_bid_sz': 10,
                 'yes_ask_sz': 10},
    }]
    out = tfc.simulate_event(
        'e', reqs, markets, outcomes={'a': True},
        copy_fraction=1.0, extra_ticks=1, fee_per_share=0,
        max_slippage=.05)
    assert out['fills'] == 0
    assert out['buy_shares'] == pytest.approx(0.0)


def test_simulate_event_maker_mode_does_not_fall_back_to_taker():
    markets = [{'idx': 0, 'conditionId': 'a'}]
    reqs = [{
        'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
        'signal_ts': 1, 'exec_ts': 2,
        'book': {'yes_bid': .3, 'yes_ask': .5, 'yes_bid_sz': 10,
                 'yes_ask_sz': 10},
    }]
    out = tfc.simulate_event(
        'e', reqs, markets, outcomes={'a': True},
        copy_fraction=1.0, extra_ticks=1, fee_per_share=0,
        require_precomputed_fill=True)
    assert out['fills'] == 0
    assert out['buy_shares'] == pytest.approx(0.0)


def test_render_markdown_accepts_current_maker_summary_fields():
    summary = {
        'verdict': 'REJECTED', 'requests': 2, 'fills': 1, 'buy_cost': 1.0,
        'merge_buy_ratio': .1, 'net_worst': -.5, 'net_best': -.5,
        'unit_edge': -.01, 'coverage': 1.0, 'unresolved_cost_fraction': 0.0,
        'top5_event_share': .2, 'peak_capital': 1.0,
        'bootstrap_95_net': [-1.0, 0.0], 'book_matched_requests': 2,
        'book_coverage': 1.0, 'maker_candidate_requests': 1,
        'filled_requests': 1, 'request_coverage': .5, 'fill_events': 2,
        'fill_rate_given_book': .5, 'events_with_fills': 1, 'events': 1,
    }
    result = {
        'status': 'EXPLORATORY_NOT_PREREGISTERED',
        'sample': {'start_date': '2026-10-14', 'end_date': '2026-10-21'},
        'summary': summary, 'protocol': {'mode': 'maker'}, 'limitations': [],
    }
    text = tfc._render_markdown(result)
    assert 'maker candidates before slippage' in text
    assert 'maker fill events' in text


def test_attach_target_quote_prices_uses_only_valid_signal_prices():
    requests = [
        {'signal_price': .72, 'side': 'no'},
        {'signal_price': None, 'side': 'yes'},
        {'signal_price': 1.2, 'side': 'yes'},
    ]
    out = tfc._attach_target_quote_prices(requests)
    assert out[0]['quote_price'] == pytest.approx(.72)
    assert 'quote_price' not in out[1]
    assert 'quote_price' not in out[2]


def test_two_sided_requests_quote_both_bids_without_observed_side():
    request = {
        'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
        'signal_ts': 1, 'exec_ts': 100, 'signal_price': .2,
        'book': {
            'yes_bid': .3, 'yes_ask': .4, 'yes_bid_sz': 10, 'yes_ask_sz': 10,
            'no_bid': .6, 'no_ask': .7, 'no_bid_sz': 10, 'no_ask_sz': 10,
        },
    }
    out = tfc._two_sided_requests([request])
    assert len(out) == 2
    assert {row['side'] for row in out} == {'yes', 'no'}
    by_side = {row['side']: row for row in out}
    assert by_side['yes']['quote_price'] == pytest.approx(.3)
    assert by_side['no']['quote_price'] == pytest.approx(.6)
    assert by_side['yes']['source_side'] == 'yes'
    assert by_side['no']['source_side'] == 'yes'
    assert all(row['target_size'] == pytest.approx(5.0) for row in out)


def test_load_book_at_requests_can_use_first_book_after_request(tmp_path):
    books = tmp_path / 'books.jsonl'
    _write_jsonl(books, [
        {'ts': 10, 'cond': 'a', 'yes_ask': .3, 'yes_ask_sz': 5},
        {'ts': 20, 'cond': 'a', 'yes_ask': .4, 'yes_ask_sz': 6},
        {'ts': 40, 'cond': 'b', 'yes_ask': .5, 'yes_ask_sz': 7},
    ])
    empty = tmp_path / 'books_empty.jsonl'
    empty.write_text('', encoding='utf-8')
    reqs = [
        {'cond': 'a', 'exec_ts': 15},
        {'cond': 'b', 'exec_ts': 30},
        {'cond': 'c', 'exec_ts': 30},
    ]
    out = tfc.load_book_at_requests(
        reqs, books, empty, selection='first_after', max_wait=20)
    assert out[0]['book']['yes_ask'] == pytest.approx(.4)
    assert out[0]['book_ts'] == pytest.approx(20.0)
    assert out[0]['book_wait'] == pytest.approx(5.0)
    assert out[1]['book']['yes_ask'] == pytest.approx(.5)
    assert out[1]['book_wait'] == pytest.approx(10.0)
    assert out[2]['book'] is None


def test_first_book_after_request_times_out_and_honors_empty_tombstone(tmp_path):
    books = tmp_path / 'books.jsonl'
    _write_jsonl(books, [
        {'ts': 10, 'cond': 'a', 'yes_ask': .3, 'yes_ask_sz': 5},
        {'ts': 50, 'cond': 'a', 'yes_ask': .4, 'yes_ask_sz': 5},
    ])
    empty = tmp_path / 'books_empty.jsonl'
    _write_jsonl(empty, [
        {'ts': 25, 'cond': 'b', 'empty': True},
        {'ts': 26, 'cond': 'b', 'yes_ask': .6, 'yes_ask_sz': 5},
    ])
    reqs = [
        {'cond': 'a', 'exec_ts': 20},
        {'cond': 'b', 'exec_ts': 20},
    ]
    out = tfc.load_book_at_requests(
        reqs, books, empty, selection='first_after', max_wait=20)
    assert out[0]['book'] is None
    assert out[0]['book_ts'] is None
    assert out[1]['book'] is None
    assert out[1]['book_ts'] == pytest.approx(25.0)
    assert out[1]['book_wait'] == pytest.approx(5.0)


def test_first_book_after_fill_is_timestamped_when_fresh_book_arrives():
    markets = [{'idx': 0, 'conditionId': 'a'}]
    req = {
        'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
        'signal_price': .3, 'signal_ts': 10, 'exec_ts': 15,
        'book_selection': 'first_after', 'book_ts': 25, 'book_wait': 10,
        'book': {'yes_ask': .29, 'yes_ask_sz': 10, 'tick': .01},
    }
    out = tfc.simulate_event(
        'e', [req], markets, outcomes={'a': True},
        copy_fraction=1.0, extra_ticks=1, fee_per_share=0,
        max_slippage=.01)
    assert out['fills'] == 1
    fill = out['fills_detail'][0]
    assert fill['ts'] == pytest.approx(25.0)
    assert fill['signal_price'] == pytest.approx(.3)
    assert fill['book_selection'] == 'first_after'
    assert fill['book_ts'] == pytest.approx(25.0)
    assert fill['book_wait'] == pytest.approx(10.0)
    assert fill['outcome_yes'] is True
    assert fill['payout_unit'] == pytest.approx(1.0)


def test_slippage_rejected_request_does_not_consume_shared_visible_depth():
    book = {'yes_ask': .40, 'yes_ask_sz': 5, 'tick': .01}
    reqs = [
        {'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
         'signal_price': .30, 'signal_ts': 1, 'exec_ts': 2, 'book': book},
        {'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 10,
         'signal_price': .40, 'signal_ts': 1, 'exec_ts': 2, 'book': book},
    ]
    out = tfc.simulate_event(
        'e', reqs, [{'idx': 0, 'conditionId': 'a'}], outcomes={'a': True},
        copy_fraction=1.0, extra_ticks=1, fee_per_share=0,
        max_slippage=.01)
    assert out['fills'] == 1
    assert out['buy_shares'] == pytest.approx(5.0)
    assert out['fills_detail'][0]['request_index'] == 1


def test_first_after_uses_final_state_for_same_timestamp_book_rows(tmp_path):
    books = tmp_path / 'books.jsonl'
    _write_jsonl(books, [
        {'ts': 25, 'cond': 'a', 'yes_ask': .40, 'yes_ask_sz': 5},
    ])
    empty = tmp_path / 'books_empty.jsonl'
    _write_jsonl(empty, [
        {'ts': 25, 'cond': 'a', 'empty': True},
    ])
    out = tfc.load_book_at_requests(
        [{'cond': 'a', 'exec_ts': 20}], books, empty,
        selection='first_after', max_wait=20)
    assert out[0]['book'] is None
    assert out[0]['book_ts'] == pytest.approx(25.0)


def test_simulate_event_exposes_unresolved_condition_inventory():
    req = {
        'event': 'e', 'cond': 'a', 'side': 'yes', 'target_size': 5,
        'signal_price': .4, 'signal_ts': 1, 'exec_ts': 2,
        'fill_price': .4, 'fill_size': 5,
        'book': {'yes_ask': .39, 'yes_ask_sz': 10},
    }
    out = tfc.simulate_event(
        'e', [req], [{'idx': 0, 'conditionId': 'a'}], outcomes={},
        copy_fraction=1.0, extra_ticks=1, fee_per_share=0,
        require_precomputed_fill=True)
    assert len(out['unresolved_conditions']) == 1
    row = out['unresolved_conditions'][0]
    assert row['cond'] == 'a'
    assert row['yes'] == pytest.approx(5.0)
    assert row['no'] == pytest.approx(0.0)
    assert row['spent'] == pytest.approx(2.0)
    assert row['max_payout'] == pytest.approx(5.0)
