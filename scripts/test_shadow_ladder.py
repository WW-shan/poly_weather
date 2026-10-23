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
