import hashlib

import pytest

import observer_resume as resume


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fixture(tmp_path):
    stable = tmp_path / 'stable.py'
    fetcher = tmp_path / 'fetch_activity_window.py'
    stable.write_text('stable-v1\n')
    fetcher.write_text('fetcher-v2\n')
    prereg = {'inputs': {
        'stable': {'path': 'stable.py', 'sha256': _hash(stable)},
        'fetch_activity_window': {
            'path': 'fetch_activity_window.py', 'sha256': '0' * 64},
    }}
    amendment = {
        'changes': {
            'input_replacements': {
                'fetch_activity_window': {
                    'old_sha256': '0' * 64,
                    'new_sha256': _hash(fetcher),
                },
            },
        },
    }
    return tmp_path, prereg, amendment


def test_amendment_binds_only_the_replaced_fetcher_hash(tmp_path):
    root, prereg, amendment = _fixture(tmp_path)
    resume.check_inputs(prereg, root=root, amendment=amendment)


def test_amendment_refuses_an_unlisted_input_replacement(tmp_path):
    root, prereg, amendment = _fixture(tmp_path)
    amendment['changes']['input_replacements']['stable'] = {
        'old_sha256': prereg['inputs']['stable']['sha256'],
        'new_sha256': 'f' * 64,
    }
    with pytest.raises(RuntimeError, match='unsupported input replacement'):
        resume.check_inputs(prereg, root=root, amendment=amendment)


def test_amendment_refuses_wrong_new_fetcher_hash(tmp_path):
    root, prereg, amendment = _fixture(tmp_path)
    amendment['changes']['input_replacements']['fetch_activity_window'][
        'new_sha256'] = 'f' * 64
    with pytest.raises(RuntimeError, match='input hash mismatch'):
        resume.check_inputs(prereg, root=root, amendment=amendment)
