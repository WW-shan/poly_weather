#!/usr/bin/env python3
"""Static and behavioral checks for the VPS deployment configuration."""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(path):
    return open(os.path.join(ROOT, path)).read()


def sdk_version_command(preflight):
    match = re.search(
        r'"\$PY" -c \'([^\']*importlib\.metadata[^\']*)\'', preflight)
    assert match, 'preflight missing polymarket-client version command'
    return match.group(1)


def run_sdk_version_check(command, installed_version, optimize):
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, 'sitecustomize.py'), 'w') as fh:
            fh.write(
                'import importlib.metadata\n'
                'import os\n'
                '_real_version = importlib.metadata.version\n'
                'def version(name):\n'
                '    if name == "polymarket-client":\n'
                '        return os.environ["TEST_POLYMARKET_VERSION"]\n'
                '    return _real_version(name)\n'
                'importlib.metadata.version = version\n')
        env = os.environ.copy()
        env['PYTHONPATH'] = os.pathsep.join(
            [tmp, env.get('PYTHONPATH', '')]).rstrip(os.pathsep)
        env['TEST_POLYMARKET_VERSION'] = installed_version
        env.pop('PYTHONOPTIMIZE', None)
        if optimize:
            env['PYTHONOPTIMIZE'] = '1'
        return subprocess.run(
            [sys.executable, '-c', command], env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def main():
    watchdog = read('deploy/systemd/poly-weather-watchdog.service')
    live = read('deploy/systemd/poly-weather-live.service')
    readme = read('deploy/README.md')

    for name, unit in [('watchdog', watchdog), ('live', live)]:
        assert 'ExecStart=/opt/poly_weather/.venv/bin/python3' in unit, name
        assert 'Restart=always' in unit, name
        assert 'WorkingDirectory=/opt/poly_weather' in unit, name

    assert 'ConditionPathExists=/etc/poly-weather/ALLOW_LIVE' in live
    # The current candidate is the combined paper arm B, not the legacy
    # single-sleeve live.py candidate.
    assert 'scripts/live_combined.py --profile cap1000_atcap3c' in live
    assert 'scripts/live.py --loop' not in live
    for flag in ('--profile cap1000_atcap3c', '--interval 30', '--live',
                 '--confirm-live', '--merge', '--redeem'):
        assert flag in live, f'live.service missing {flag}'
    assert 'python3 -m venv .venv' in readme
    assert '.venv/bin/pip install -r requirements.txt' in readme
    assert '/opt/poly_weather/.venv/bin/python3' in readme
    preflight = read('deploy/preflight.sh')
    assert 'live.py --check' in preflight
    assert 'live_combined.py --profile cap1000_atcap3c --preflight' in preflight
    assert 'live_combined.py --show-config --profile cap1000_atcap3c' in preflight
    assert '"profile": "cap1000_atcap3c"' in preflight
    assert 'live_combined.py --profile cap1000_atcap3c --check-live-gates' in preflight
    assert 'tape_check' in preflight and 'latest weather book age' in preflight
    assert "PM_MAX_BOOK_AGE_S" in preflight
    for profile_value in ('"q_base_size": 25', '"q_premium_size": 10',
                          '"q_tail_size": 5', '"low_size": 20',
                          '"low_min_edge": 0.03', '"low_min_hours": 24',
                          '"low_max_hours": 48', '"exposure": 1000',
                          '"low_min_hours": 24', '"low_max_hours": 48',
                          '"max_event": 67', '"max_quotes": 75',
                          '"sleeve_priority": "low-q"'):
        assert profile_value in preflight, profile_value
    assert 'ALLOW_LIVE' in preflight
    assert 'sudo -u polyweather bash deploy/preflight.sh' in readme
    assert 'scripts/live_combined.py --profile cap1000_atcap3c' in readme
    assert 'PM_PROXY=' in readme
    assert 'PM_PROXY empty (direct)' in preflight
    assert 'PM_PROXY unset; code defaults to local SOCKS5' in preflight
    assert 'import eth_account, socksio' in preflight
    assert 'AsyncSecureClient' in preflight
    assert 'UserSpec' in preflight
    assert 'hasattr(AsyncSecureClient,"subscribe")' in preflight
    assert 'send_order_heartbeat' in preflight
    for sdk_method in ('create_limit_order', 'post_orders', 'place_market_order',
                       'merge_multiple_positions', 'redeem_positions',
                       'wait_for_order_fill_settlement'):
        assert sdk_method in preflight, sdk_method
    assert 'socksio' in read('requirements.txt')
    assert 'polymarket-client==0.14.0' in readme
    assert 'polymarket-client>=0.14' not in readme
    assert 'polymarket-client>=0.14' not in preflight
    assert 'polymarket_client' not in preflight
    assert 'install -o polyweather -g polyweather -m 600' in readme
    assert 'sudo -u polyweather bash deploy/preflight.sh' in readme
    assert 're-running as polyweather' in preflight
    assert 'env not readable by' in preflight
    assert 'sudo useradd --create-home --shell /bin/bash polyweather' in readme
    assert readme.index('install -d -o polyweather -g polyweather /opt/poly_weather') < \
        readme.index('git clone <你的仓库地址> /opt/poly_weather')
    assert 'chown -R polyweather:polyweather /opt/poly_weather' in readme
    print('deploy config: venv + guarded live service : OK')


def test_deploy_config():
    main()


def test_sdk_version_gate_rejects_mismatch_with_optimized_python():
    command = sdk_version_command(read('deploy/preflight.sh'))
    for optimize in (False, True):
        mode = 'PYTHONOPTIMIZE=1' if optimize else 'normal'
        matching = run_sdk_version_check(command, '0.14.0', optimize)
        assert matching.returncode == 0, (mode, matching.stderr)
        mismatching = run_sdk_version_check(command, '0.14.1', optimize)
        assert mismatching.returncode != 0, \
            f'{mode}: 0.14.1 passed the SDK version gate'


if __name__ == '__main__':
    main()
