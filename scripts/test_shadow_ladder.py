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
