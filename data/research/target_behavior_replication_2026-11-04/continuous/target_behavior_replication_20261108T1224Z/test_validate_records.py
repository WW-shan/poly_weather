import json, pathlib, sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import validate_records as v

def test_validate_current_records():
    r=v.validate(pathlib.Path(__file__).resolve().parent)
    assert r['ok'], r['errors']
    assert r['cycle'] >= 8
    assert r['counts']['HYPOTHESES.tsv'] >= 8
