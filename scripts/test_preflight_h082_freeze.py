import hashlib
import json

import preflight_h082_freeze as pf


def test_preflight_passes_when_hashes_match(tmp_path):
    (tmp_path / 'scripts').mkdir()
    source = tmp_path / 'scripts' / 'evaluator.py'
    source.write_text('print("x")\n', encoding='utf-8')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    prereg = tmp_path / 'PREREG.json'
    prereg.write_text(json.dumps({
        'frozen_code': {'evaluator': {
            'path': 'scripts/evaluator.py', 'sha256': digest}}}),
        encoding='utf-8')
    (tmp_path / 'PREREG_SHA256').write_text(
        hashlib.sha256(prereg.read_bytes()).hexdigest() + '\n', encoding='utf-8')
    result = pf.check(prereg, tmp_path)
    assert result['all_match'] is True
    assert result['files'][0]['match'] is True
    assert result['prereg_sidecar_match'] is True


def test_preflight_fails_on_changed_file_or_sidecar(tmp_path):
    (tmp_path / 'scripts').mkdir()
    source = tmp_path / 'scripts' / 'evaluator.py'
    source.write_text('print("x")\n', encoding='utf-8')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    prereg = tmp_path / 'PREREG.json'
    prereg.write_text(json.dumps({
        'frozen_code': {'evaluator': {
            'path': 'scripts/evaluator.py', 'sha256': digest}}}),
        encoding='utf-8')
    (tmp_path / 'PREREG_SHA256').write_text('0' * 64 + '\n', encoding='utf-8')
    assert pf.check(prereg, tmp_path)['all_match'] is False
    source.write_text('print("changed")\n', encoding='utf-8')
    (tmp_path / 'PREREG_SHA256').write_text(
        hashlib.sha256(prereg.read_bytes()).hexdigest() + '\n', encoding='utf-8')
    assert pf.check(prereg, tmp_path)['all_match'] is False
