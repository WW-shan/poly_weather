import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from asset_index import AssetIndex, build_asset_index, ensure_asset_index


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


def test_ensure_does_not_rebuild_valid_index_when_inputs_are_newer(tmp_path):
    db = tmp_path / 'tokens.sqlite'
    idx = AssetIndex(str(db))
    idx.update_rows([dict(conditionId='c1', yes='y1', no='n1')])
    idx.close()
    before = os.stat(db).st_ino
    source = tmp_path / 'u.jsonl'
    source.write_text(json.dumps(dict(rows=[
        dict(conditionId='c2', yes='y2', no='n2')])) + '\n')
    os.utime(db, (1, 1))
    ensure_asset_index(str(db), [str(source)])
    assert os.stat(db).st_ino == before
    idx = AssetIndex(str(db))
    idx.update_rows([dict(conditionId='c2', yes='y2', no='n2')])
    assert idx.get('y2') == ('c2', 'yes')


def test_ensure_refuses_corrupt_index(tmp_path):
    db = tmp_path / 'tokens.sqlite'
    db.write_bytes(b'not a sqlite database' * 100)
    try:
        ensure_asset_index(str(db), [])
    except RuntimeError as exc:
        assert 'corrupt' in str(exc)
    else:
        raise AssertionError('corrupt index was accepted')


def test_asset_index_refuses_conflicting_remap(tmp_path):
    idx = AssetIndex(str(tmp_path / 'tokens.sqlite'))
    assert idx.update_rows([dict(conditionId='c1', yes='y1', no='n1')]) == 2
    assert idx.get('y1') == ('c1', 'yes')
    try:
        idx.update_rows([dict(conditionId='c2', yes='y1', no='n2')])
    except ValueError as exc:
        assert 'already maps' in str(exc)
    else:
        raise AssertionError('conflicting token remap was accepted')
    assert idx.get('y1') == ('c1', 'yes')
    assert idx.get('n1') == ('c1', 'no')


def test_asset_index_refuses_within_batch_conflict(tmp_path):
    idx = AssetIndex(str(tmp_path / 'tokens.sqlite'))
    try:
        idx.update_rows([
            dict(conditionId='c1', yes='same', no='n1'),
            dict(conditionId='c2', yes='same', no='n2'),
        ])
    except ValueError as exc:
        assert 'maps to both' in str(exc)
    else:
        raise AssertionError('within-batch token conflict was accepted')
    assert idx.get('same') is None


def test_build_asset_index_refuses_conflict_without_clobbering(tmp_path):
    db = tmp_path / 'tokens.sqlite'
    idx = AssetIndex(str(db))
    idx.update_rows([dict(conditionId='c1', yes='y1', no='n1')])
    idx.close()
    before = db.read_bytes()
    source = tmp_path / 'u.json'
    source.write_text(json.dumps([
        dict(conditionId='c1', yes='y1', no='n1'),
        dict(conditionId='c2', yes='y1', no='n2'),
    ]))
    try:
        build_asset_index(str(db), [str(source)], force=True)
    except ValueError as exc:
        assert 'maps to both' in str(exc)
    else:
        raise AssertionError('conflicting build was accepted')
    assert db.read_bytes() == before
    assert not os.path.exists(str(db) + '.tmp')
