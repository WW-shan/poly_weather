#!/usr/bin/env python3
"""Static checks for the VPS deployment units and instructions."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(path):
    return open(os.path.join(ROOT, path)).read()


def main():
    watchdog = read('deploy/systemd/poly-weather-watchdog.service')
    live = read('deploy/systemd/poly-weather-live.service')
    readme = read('deploy/README.md')

    for name, unit in [('watchdog', watchdog), ('live', live)]:
        assert 'ExecStart=/opt/poly_weather/.venv/bin/python3' in unit, name
        assert 'Restart=always' in unit, name
        assert 'WorkingDirectory=/opt/poly_weather' in unit, name

    assert 'ConditionPathExists=/etc/poly-weather/ALLOW_LIVE' in live
    # the service must launch the current paper-proven profile, not defaults
    for flag in ('--highest-only', '--max-exposure 7500', '--size 100',
                 '--min-leg-price 0.80', '--stable-3h 0.03'):
        assert flag in live, f'live.service missing {flag}'
    assert 'python3 -m venv .venv' in readme
    assert '.venv/bin/pip install -r requirements.txt' in readme
    assert '/opt/poly_weather/.venv/bin/python3' in readme
    preflight = read('deploy/preflight.sh')
    assert 'live.py --check' in preflight
    assert 'live.py --preflight' in preflight
    assert '--show-config' in preflight and 'off_grid_or_undersized=0' in preflight
    assert 'ALLOW_LIVE' in preflight
    assert 'sudo -u polyweather bash deploy/preflight.sh' in readme
    assert 'PM_PROXY=' in readme
    assert 'PM_PROXY empty (direct)' in preflight
    assert 'PM_PROXY unset; code defaults to local SOCKS5' in preflight
    assert 'import polymarket, eth_account' in preflight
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


if __name__ == '__main__':
    main()
