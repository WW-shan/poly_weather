"""Regression tests for the universe repair collector."""
import json

import rebuild_universe as ru


def test_collect_ignores_non_object_and_bad_rows(tmp_path):
    hist = tmp_path / 'hist.jsonl'
    uni = tmp_path / 'universe.json'
    uni.write_text('[]')
    hist.write_text('\n'.join([
        '[]',
        '{"ts": 100, "rows": "not-a-list"}',
        json.dumps({'ts': 200, 'rows': []}),
    ]) + '\n')
    merged, before, snapshots = ru.collect(str(hist), str(uni), hours=999999)
    assert merged == [] and before == 0 and snapshots == 1
