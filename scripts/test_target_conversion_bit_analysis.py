import json

import target_conversion_bit_analysis as tca


def test_analyze_bits_maps_indices_and_counts_side_composition():
    metadata = {
        'e1': {
            '0': {'conditionId': 'a'},
            '1': {'conditionId': 'b'},
            '2': {'conditionId': 'c'},
        }
    }
    pair_rows = [
        {'event': 'e1', 'cond': 'a', 'first_side': 'no', 'first_price': 0.8,
         'pair_cost': 0.98},
        {'event': 'e1', 'cond': 'b', 'first_side': 'no', 'first_price': 0.7,
         'pair_cost': 0.97},
        {'event': 'e1', 'cond': 'c', 'first_side': 'yes', 'first_price': 0.2,
         'pair_cost': 0.99},
    ]
    conversions = [
        {'event': 'e1', 'ts': 10, 'bits': [0, 1], 'labelsComplete': True,
         'metadataComplete': True},
    ]
    out = tca.analyze_bits(
        conversions, metadata, pair_rows, start_ts=0, end_ts=20)
    assert out['two_bit_contexts'] == 1
    assert out['side_composition']['no_no'] == 1
    assert out['position_pairs']['1,2'] == 1
    assert out['match_counts']['pair_cost_low'] == 1


def test_load_ledger_metadata_from_jsonl(tmp_path):
    path = tmp_path / 'ledger.jsonl'
    path.write_text(json.dumps({
        'event': 'e1',
        'markets': [{'idx': 0, 'conditionId': 'a'}],
    }) + '\n', encoding='utf-8')
    out = tca.load_ledger_metadata(path)
    assert out['e1'][0]['conditionId'] == 'a'


def test_selected_range_positions_differ_from_full_ladder_positions():
    metadata = {'e1': {
        0: {'conditionId': 'a'}, 1: {'conditionId': 'b'},
        2: {'conditionId': 'c'}, 3: {'conditionId': 'd'}}}
    pair_rows = [
        {'event': 'e1', 'cond': 'a', 'first_side': 'no', 'first_price': .8,
         'pair_cost': .98},
        {'event': 'e1', 'cond': 'b', 'first_side': 'no', 'first_price': .7,
         'pair_cost': .97},
        {'event': 'e1', 'cond': 'd', 'first_side': 'yes', 'first_price': .2,
         'pair_cost': .99},
    ]
    conversions = [{'event': 'e1', 'ts': 10, 'bits': [0, 3],
                    'labelsComplete': True, 'metadataComplete': True}]
    out = tca.analyze_bits(
        conversions, metadata, pair_rows, start_ts=0, end_ts=20)
    assert out['full_ladder_position_pairs']['1,4'] == 1
    assert out['selected_position_pairs']['1,3'] == 1
