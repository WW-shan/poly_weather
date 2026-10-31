import json

import target_conversions as tc


def test_load_conversion_rows_merges_sources_and_deduplicates(tmp_path):
    activity = tmp_path / 'activity.json'
    windows = tmp_path / 'window.jsonl'
    rows = [
        {'timestamp': 2, 'type': 'CONVERSION', 'transactionHash': '0xa', 'eventSlug': 'e1'},
        {'timestamp': 1, 'type': 'TRADE', 'transactionHash': '0xt', 'eventSlug': 'e1'},
        {'timestamp': 3, 'type': 'CONVERSION', 'transactionHash': '0xc', 'eventSlug': 'e2'},
    ]
    activity.write_text(json.dumps(rows))
    extra = [
        {'timestamp': 2, 'type': 'CONVERSION', 'transactionHash': '0xa', 'eventSlug': 'e1'},
        {'timestamp': 4, 'type': 'CONVERSION', 'transactionHash': '0xd', 'eventSlug': 'e3'},
    ]
    windows.write_text('\n'.join(json.dumps(row) for row in extra) + '\n')
    out = tc.load_conversion_rows([activity, windows])
    assert [row['transactionHash'] for row in out] == ['0xa', '0xc', '0xd']
    assert [row['timestamp'] for row in out] == [2, 3, 4]
