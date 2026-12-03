import hashlib
import json

import pytest

import target_forward_delay_sensitivity as delay


def _write_jsonl(path, rows):
    path.write_text(
        ''.join(json.dumps(row, sort_keys=True) + '\n' for row in rows),
        encoding='utf-8',
    )


def _signal(cond='a', *, signal_ts=100.0, side='yes', signal_price=.20):
    return {
        'event': 'e',
        'cond': cond,
        'side': side,
        'target_size': 5.0,
        'signal_price': signal_price,
        'signal_ts': signal_ts,
        'exec_ts': signal_ts + 30.0,
        'book': {
            'cond': cond,
            'ts': signal_ts + 30.0,
            'yes_bid': .10,
            'yes_ask': .20,
            'yes_bid_sz': 10,
            'yes_ask_sz': 10,
            'no_bid': .80,
            'no_ask': .90,
            'no_bid_sz': 10,
            'no_ask_sz': 10,
            'tick': .01,
        },
        'book_ts': signal_ts + 30.0,
        'book_wait': 0.0,
        'book_age': None,
        'book_selection': 'first_after',
        'markets': [{'idx': 0, 'conditionId': cond}],
        'source_order_hash': '0x' + cond * 2,
    }


def _books():
    return [
        {'ts': 110, 'cond': 'a', 'yes_bid': .10, 'yes_ask': .20,
         'yes_bid_sz': 10, 'yes_ask_sz': 10, 'no_bid': .80,
         'no_ask': .90, 'no_bid_sz': 10, 'no_ask_sz': 10, 'tick': .01},
        {'ts': 170, 'cond': 'a', 'yes_bid': .10, 'yes_ask': .20,
         'yes_bid_sz': 10, 'yes_ask_sz': 10, 'no_bid': .80,
         'no_ask': .90, 'no_bid_sz': 10, 'no_ask_sz': 10, 'tick': .01},
        {'ts': 210, 'cond': 'b', 'yes_bid': .40, 'yes_ask': .50,
         'yes_bid_sz': 10, 'yes_ask_sz': 10, 'no_bid': .50,
         'no_ask': .60, 'no_bid_sz': 10, 'no_ask_sz': 10, 'tick': .01},
    ]


def test_rebase_signal_delay_preserves_selection_and_clears_old_book():
    source = _signal()
    out = delay.rebase_signal_delay([source], 5)

    assert len(out) == 1
    assert out[0]['exec_ts'] == pytest.approx(105.0)
    assert out[0]['signal_ts'] == source['signal_ts']
    assert out[0]['cond'] == source['cond']
    assert out[0]['side'] == source['side']
    assert out[0]['target_size'] == source['target_size']
    assert out[0]['signal_price'] == source['signal_price']
    assert out[0]['book'] is None
    assert out[0]['book_ts'] is None
    assert out[0]['book_wait'] is None
    assert out[0]['book_age'] is None
    assert out[0]['book_selection'] is None
    # The frozen source object must not be mutated.
    assert source['exec_ts'] == pytest.approx(130.0)
    assert source['book'] is not None


def test_load_frozen_signals_verifies_source_hash_and_count(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    signals = [_signal()]
    _write_jsonl(source / 'selected_signals.jsonl', signals)
    digest = hashlib.sha256(
        (source / 'selected_signals.jsonl').read_bytes()).hexdigest()
    result = {
        'settlement_refresh': {'source_signals_sha256': digest},
        'primary': {'summary_by_fee': {'0.0000': {'requests': 1}}},
    }
    (source / 'result.json').write_text(
        json.dumps(result, sort_keys=True) + '\n', encoding='utf-8')

    loaded, meta = delay.load_frozen_signals(source)

    assert len(loaded) == 1
    assert meta['signals_sha256'] == digest
    assert meta['expected_signals_sha256'] == digest
    assert meta['signals_count'] == 1
    assert meta['expected_signals_count'] == 1


def test_load_frozen_signals_rejects_tampered_frozen_signal_file(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    signals = [_signal()]
    _write_jsonl(source / 'selected_signals.jsonl', signals)
    expected = hashlib.sha256(b'not-the-file').hexdigest()
    result = {
        'settlement_refresh': {'source_signals_sha256': expected},
        'primary': {'summary_by_fee': {'0.0000': {'requests': 1}}},
    }
    (source / 'result.json').write_text(
        json.dumps(result, sort_keys=True) + '\n', encoding='utf-8')

    with pytest.raises(ValueError, match='signal hash'):
        delay.load_frozen_signals(source)


def test_evaluate_delay_rebuilds_first_causal_book_for_each_delay(tmp_path):
    books = tmp_path / 'books.jsonl'
    empty = tmp_path / 'books_empty.jsonl'
    _write_jsonl(books, _books())
    empty.write_text('', encoding='utf-8')
    signals = [_signal('a', signal_ts=100.0), _signal('b', signal_ts=200.0,
                                                       signal_price=.50)]

    out5 = delay.evaluate_delay(
        signals, {'a': True, 'b': False}, books, empty,
        delay_seconds=5, max_book_wait=300, extra_ticks=1.0,
        max_slippage=.01, fee_per_share=0.0)
    out60 = delay.evaluate_delay(
        signals, {'a': True, 'b': False}, books, empty,
        delay_seconds=60, max_book_wait=300, extra_ticks=1.0,
        max_slippage=.01, fee_per_share=0.0)

    assert out5['summary']['requests'] == 2
    assert out60['summary']['requests'] == 2
    assert [row['exec_ts'] for row in out5['requests']] == pytest.approx([105, 205])
    assert [row['exec_ts'] for row in out60['requests']] == pytest.approx([160, 260])
    assert out5['requests'][0]['book_ts'] == pytest.approx(110)
    assert out5['requests'][1]['book_ts'] == pytest.approx(210)
    assert out5['requests'][0]['book_wait'] == pytest.approx(5)
    assert out60['requests'][0]['book_ts'] == pytest.approx(170)
    assert out60['requests'][1]['book'] is None
    assert out5['execution']['book_matched'] == 2
    assert out60['execution']['book_matched'] == 1


def test_run_sensitivity_writes_each_delay_and_reconciles_requests(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    signals = [_signal('a', signal_ts=100.0), _signal('b', signal_ts=200.0,
                                                       signal_price=.50)]
    _write_jsonl(source / 'selected_signals.jsonl', signals)
    digest = hashlib.sha256(
        (source / 'selected_signals.jsonl').read_bytes()).hexdigest()
    (source / 'result.json').write_text(json.dumps({
        'settlement_refresh': {'source_signals_sha256': digest},
        'primary': {'summary_by_fee': {'0.0000': {'requests': 2}}},
    }, sort_keys=True) + '\n', encoding='utf-8')
    books = tmp_path / 'books.jsonl'
    empty = tmp_path / 'books_empty.jsonl'
    _write_jsonl(books, _books())
    empty.write_text('', encoding='utf-8')
    output = tmp_path / 'out'

    result = delay.run_sensitivity(
        source_dir=source,
        outcomes={'a': True, 'b': False},
        books_path=books,
        empty_books_path=empty,
        output_dir=output,
        delays=(5, 60),
    )

    assert list(result['delays']) == ['5', '60']
    assert result['audit']['ok'] is True
    assert result['source']['signals_sha256'] == digest
    assert (output / 'requests_delay_5s.jsonl').read_text().count('\n') == 2
    assert (output / 'requests_delay_60s.jsonl').read_text().count('\n') == 2
    written = json.loads((output / 'RESULT.json').read_text())
    assert written['audit']['ok'] is True
    assert set(written['delays']) == {'5', '60'}


def test_execution_diagnostics_book_wait_covers_slippage_blocked_books():
    loaded = [
        {
            'side': 'yes', 'signal_price': .20, 'book_wait': 5.0,
            'book': {'yes_ask': .20, 'yes_ask_sz': 5, 'tick': .01},
        },
        {
            'side': 'yes', 'signal_price': .10, 'book_wait': 100.0,
            'book': {'yes_ask': .50, 'yes_ask_sz': 5, 'tick': .01},
        },
    ]
    out = delay._execution_diagnostics(
        loaded, {'fills': 1}, [], extra_ticks=1.0, max_slippage=.01)
    assert out['book_wait_max_seconds'] == pytest.approx(100.0)
    assert out['book_wait_p90_seconds'] == pytest.approx(90.5)


def test_run_sensitivity_supports_custom_fee_set(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    signals = [_signal('a', signal_ts=100.0)]
    _write_jsonl(source / 'selected_signals.jsonl', signals)
    digest = hashlib.sha256(
        (source / 'selected_signals.jsonl').read_bytes()).hexdigest()
    (source / 'result.json').write_text(json.dumps({
        'settlement_refresh': {'source_signals_sha256': digest},
        'primary': {'summary_by_fee': {'0.0000': {'requests': 1}}},
    }, sort_keys=True) + '\n', encoding='utf-8')
    books = tmp_path / 'books.jsonl'
    empty = tmp_path / 'books_empty.jsonl'
    _write_jsonl(books, _books())
    empty.write_text('', encoding='utf-8')

    result = delay.run_sensitivity(
        source_dir=source,
        outcomes={'a': True},
        books_path=books,
        empty_books_path=empty,
        output_dir=tmp_path / 'out',
        delays=(5,),
        fees=(0,),
    )

    assert set(result['delays']['5']['summary_by_fee']) == {'0.0000'}


def test_run_sensitivity_loads_verified_outcomes_from_settled_path(
        tmp_path, monkeypatch):
    source = tmp_path / 'source'
    source.mkdir()
    signals = [_signal('a', signal_ts=100.0)]
    _write_jsonl(source / 'selected_signals.jsonl', signals)
    digest = hashlib.sha256(
        (source / 'selected_signals.jsonl').read_bytes()).hexdigest()
    (source / 'result.json').write_text(json.dumps({
        'settlement_refresh': {'source_signals_sha256': digest},
        'primary': {'summary_by_fee': {'0.0000': {'requests': 1}}},
    }, sort_keys=True) + '\n', encoding='utf-8')
    books = tmp_path / 'books.jsonl'
    empty = tmp_path / 'books_empty.jsonl'
    settled = tmp_path / 'settled.json'
    _write_jsonl(books, _books())
    empty.write_text('', encoding='utf-8')
    settled.write_text('{}\n', encoding='utf-8')
    monkeypatch.setattr(
        delay.refresh, 'load_verified_outcomes', lambda path: {'a': True})

    result = delay.run_sensitivity(
        source_dir=source,
        settled_path=settled,
        books_path=books,
        empty_books_path=empty,
        output_dir=tmp_path / 'out',
        delays=(5,),
        fees=(0,),
    )

    assert result['source']['verified_traded_conditions'] == 1
    assert result['source']['settled_sha256'] == delay._sha256(settled)


def test_run_sensitivity_counts_filled_conditions_not_all_selected(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    a = _signal('a', signal_ts=100.0)
    b = _signal('b', signal_ts=200.0, signal_price=.50)
    b['book'] = None
    b['book_ts'] = None
    b['book_wait'] = None
    b['book_selection'] = None
    _write_jsonl(source / 'selected_signals.jsonl', [a, b])
    digest = hashlib.sha256(
        (source / 'selected_signals.jsonl').read_bytes()).hexdigest()
    (source / 'result.json').write_text(json.dumps({
        'settlement_refresh': {'source_signals_sha256': digest},
        'primary': {
            'summary_by_fee': {'0.0000': {'requests': 2, 'fills': 1}},
            'summary': {'requests': 2, 'fills': 1, 'traded_conditions': 1},
        },
    }, sort_keys=True) + '\n', encoding='utf-8')
    books = tmp_path / 'books.jsonl'
    empty = tmp_path / 'books_empty.jsonl'
    _write_jsonl(books, _books())
    empty.write_text('', encoding='utf-8')

    result = delay.run_sensitivity(
        source_dir=source,
        outcomes={'a': True, 'b': False},
        books_path=books,
        empty_books_path=empty,
        output_dir=tmp_path / 'out',
        delays=(5,),
        fees=(0,),
    )

    assert result['source']['selected_conditions'] == 2
    assert result['source']['traded_conditions'] == 1
    assert result['source']['verified_traded_conditions'] == 1
    assert result['source']['settlement_coverage'] == pytest.approx(1.0)
    assert json.loads((tmp_path / 'out' / 'EFFECTIVE_OUTCOMES.json').read_text()) == {
        'a': True}
