import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shadow


def test_end_offsets_start_new_arms_at_current_eof(tmp_path):
    a = tmp_path / 'a.jsonl'
    b = tmp_path / 'b.jsonl'
    a.write_bytes(b'x' * 123)
    b.write_bytes(b'y' * 7)
    assert shadow.end_offsets([str(a), str(b)]) == {'a.jsonl': 123, 'b.jsonl': 7}


def test_price_ladder_extends_deeper_and_respects_tick_floor():
    assert shadow.price_ladder(0.901, 0.001, 3) == [0.901, 0.900, 0.899, 0.898]
    assert shadow.price_ladder(0.002, 0.001, 3) == [0.002, 0.001]


def test_price_ladder_zero_levels_keeps_base_only():
    assert shadow.price_ladder(0.901, 0.001, 0) == [0.901]


def test_ladder_order_rows_budget_base_first():
    quotes = [(2, 'a', None, dict(token='n1', price=0.90, size=10)),
              (1, 'b', None, dict(token='n2', price=0.80, size=10))]
    rows = shadow.ladder_order_rows(quotes, {'a': 0.01, 'b': 0.01},
                                    ladder=1, budget=25.91)
    assert [(r['cond'], r['price']) for r in rows] == [
        ('a', 0.90), ('b', 0.80), ('a', 0.89)], rows
    assert sum(r['price'] * r['size'] for r in rows) <= 25.91
    print('shadow ladder order budget is base-first    : OK')


def test_ladder_respects_min_leg_for_in_band_base():
    quotes = [(1, 'a', None, dict(token='n1', price=0.80, size=10))]
    rows = shadow.ladder_order_rows(quotes, {'a': 0.01}, ladder=3,
                                    min_leg=0.80)
    assert [r['price'] for r in rows] == [0.80], rows
    cheap = [(1, 'b', None, dict(token='n2', price=0.10, size=10))]
    rows2 = shadow.ladder_order_rows(cheap, {'b': 0.01}, ladder=3,
                                     min_leg=0.80)
    assert [r['price'] for r in rows2] == [0.10, 0.09, 0.08, 0.07], rows2
    print('ladder floors in-band base, keeps completion: OK')


def test_hybrid_ladder_keeps_total_size_and_splits_top():
    quotes = [(1.0, 'a', None, dict(token='n1', price=0.90, size=10))]
    rows = shadow.ladder_order_rows(quotes, {'a': 0.01}, ladder=1,
                                    hybrid=True)
    assert [(r['price'], r['size']) for r in rows] == [
        (0.90, 5.0), (0.89, 5.0), (0.88, 10.0)], rows
    assert sum(r['size'] for r in rows) == 20.0
    print('hybrid ladder splits top and keeps size  : OK')
