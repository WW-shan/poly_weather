import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from asset_index import AssetIndex, build_asset_index


def test_asset_index_upsert_and_lookup(tmp_path):
    idx = AssetIndex(str(tmp_path / 'tokens.sqlite'))
    idx.update_rows([
        dict(conditionId='c1', yes='y1', no='n1'),
        dict(conditionId='c2', yes='y2', no='n2'),
    ])
    assert idx.get('y1') == ('c1', 'yes')
    assert idx.get('n2') == ('c2', 'no')
    assert idx.get('missing') is None


def test_build_asset_index_streams_json_and_jsonl(tmp_path):
    rows = [dict(conditionId='c1', yes='y1', no='n1')]
    (tmp_path / 'u.json').write_text(json.dumps(rows))
    (tmp_path / 'u.jsonl').write_text(json.dumps(dict(rows=rows + [
        dict(conditionId='c2', yes='y2', no='n2')])) + '\n')
    db = tmp_path / 'tokens.sqlite'
    build_asset_index(str(db), [str(tmp_path / 'u.json'), str(tmp_path / 'u.jsonl')], force=True)
    idx = AssetIndex(str(db))
    assert idx.get('y2') == ('c2', 'yes')
    assert idx.count() == 4
