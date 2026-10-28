#!/usr/bin/env python3
"""End-to-end test of the watchdog's h12 first-quote recorder (pytest)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog


def _arm(root, name, quotes, second=0):
    p = root / name
    p.mkdir()
    (p / 'heartbeat.txt').write_text(f'[22:00:00] cycle 1: quotes {quotes} (0.0s)\n')
    return str(p)


def test_partial_then_complete_start(tmp_path, monkeypatch):
    root = tmp_path / 'states'
    root.mkdir()
    arms = {name: _arm(root, name, 0) for name in ('a', 'b', 'c', 'd')}
    out = tmp_path / 'forward_h12'
    monkeypatch.setattr(watchdog, 'FORWARD_H12', arms)
    monkeypatch.setattr(watchdog, 'FORWARD_H12_DIR', str(out))
    monkeypatch.setattr(watchdog, 'FORWARD_H12_FIRST', str(out / 'first_quotes.json'))
    monkeypatch.setattr(watchdog, 'FORWARD_H12_START', str(out / 'start.json'))

    assert watchdog.record_forward_h12(now='2026-10-24T00:00:00Z') is False
    assert not (out / 'start.json').exists()

    # First arm quotes -> partial start must be visible immediately.
    (root / 'a' / 'heartbeat.txt').write_text('[22:00:01] cycle 2: quotes 3 (0.0s)\n')
    assert watchdog.record_forward_h12(now='2026-10-24T00:00:01Z') is False
    start = json.load(open(out / 'start.json'))
    assert start['complete'] is False, start
    assert start['pending'] == ['b', 'c', 'd'], start
    assert start['arms']['a']['quotes'] == 3, start

    # Remaining arms appear -> complete, no pending.
    for name in ('b', 'c', 'd'):
        (root / name / 'heartbeat.txt').write_text('[22:00:02] cycle 2: quotes 4 (0.0s)\n')
    assert watchdog.record_forward_h12(now='2026-10-24T00:00:02Z') is True
    start = json.load(open(out / 'start.json'))
    assert start['complete'] is True, start
    assert start['pending'] == [], start
    assert sorted(start['arms']) == ['a', 'b', 'c', 'd'], start


def test_m3c500_arm_is_registered():
    name = 'shadow_h12s4j300m3c500_8095'
    assert name in watchdog.PROCS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert '--min-hours-to-end' in argv
    assert argv[argv.index('--min-hours-to-end') + 1] == '3'
    assert '--max-event-exposure' in argv


def test_s200_m3c500_arm_is_registered():
    name = 'shadow_h12s4j200m3c500_8095'
    assert name in watchdog.PROCS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert argv[argv.index('--size') + 1] == '200'
    assert argv[argv.index('--min-hours-to-end') + 1] == '3'


def test_s200_m3c500_8090_arm_is_registered():
    name = 'shadow_h12s4j200m3c500_8090'
    assert name in watchdog.PROCS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert argv[argv.index('--size') + 1] == '200'
    assert argv[argv.index('--max-leg-price') + 1] == '0.90'
    assert argv[argv.index('--min-hours-to-end') + 1] == '3'


def test_queue_realistic_twin_is_registered():
    name = 'shadow_h12q200m3c500_8095'
    assert name in watchdog.PROCS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert argv[argv.index('--size') + 1] == '200'
    assert '--queue' in argv and '--sticky' in argv
    assert argv[argv.index('--queue-mult') + 1] == '1'
    assert argv[argv.index('--min-hours-to-end') + 1] == '3'


def test_queue_twin_differs_only_by_queue_flags():
    base = watchdog.PROCS['shadow_h12s4j200m3c500_8095'][1]
    queued = watchdog.PROCS['shadow_h12q200m3c500_8095'][1]

    def strip(argv):
        out, i = [], 0
        while i < len(argv):
            if argv[i] == '--state-dir':
                i += 2
                continue
            if argv[i] in ('--queue', '--sticky'):
                i += 1
                continue
            if argv[i] == '--queue-mult':
                i += 2
                continue
            out.append(argv[i])
            i += 1
        return out

    assert strip(base) == strip(queued), (strip(base), strip(queued))


def test_3c_hedge_candidate_is_registered():
    name = 'shadow_h12q200m3c500h3_8095'
    assert name in watchdog.PROCS
    assert name in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert '--hedge-yes' in argv
    assert argv[argv.index('--min-edge') + 1] == '0.03'
    assert '--queue' in argv and '--sticky' in argv
    assert argv[argv.index('--size') + 1] == '200'


def test_2c_hedge_candidate_is_registered():
    name = 'shadow_h12q200m3c500h2_8095'
    assert name in watchdog.PROCS
    assert name in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert '--hedge-yes' in argv
    assert argv[argv.index('--min-edge') + 1] == '0.02'
    assert '--queue' in argv and '--sticky' in argv
    assert argv[argv.index('--size') + 1] == '200'

    h3 = watchdog.PROCS['shadow_h12q200m3c500h3_8095'][1]
    def strip(argv):
        out, i = [], 0
        while i < len(argv):
            if argv[i] in ('--state-dir', '--min-edge'):
                i += 2
                continue
            out.append(argv[i])
            i += 1
        return out

    assert strip(argv) == strip(h3), 'h2 and h3 must differ only by state-dir/min-edge'


def test_low24_48_arm_is_registered():
    name = 'shadow_low24_48_8085_8095'
    assert name in watchdog.PROCS
    assert name in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert argv[argv.index('--size') + 1] == '20'
    assert argv[argv.index('--max-leg-price') + 1] == '0.85'
    assert argv[argv.index('--min-hours-to-end') + 1] == '24'
    assert argv[argv.index('--max-hours-to-end') + 1] == '48'
    assert argv[argv.index('--max-touch-depth') + 1] == '100'
    assert argv[argv.index('--max-no-spread') + 1] == '0.04'
    assert argv[argv.index('--min-vol24') + 1] == '0'
    assert '--stable-3h' not in argv


def test_capacity_arms_are_registered():
    for name, qmax in (
            ('shadow_combined_q200h2_low_s300_c1000_8095', None),
            ('shadow_combined_q200_8090_low_s300_c1000_8095', '0.90')):
        assert name in watchdog.PROCS
        assert name in watchdog.ACTIVE_DAEMONS
        assert watchdog.FORWARD_H12[name] == f'data/{name}'
        argv = watchdog.PROCS[name][1]
        assert argv[argv.index('--max-event') + 1] == '1000'
        assert argv[argv.index('--low-size') + 1] == '300'
        assert argv[argv.index('--low-min-edge') + 1] == '0.03'
        if qmax is None:
            assert '--q-max-leg' not in argv
        else:
            assert argv[argv.index('--q-max-leg') + 1] == qmax


def test_q8590_capacity_arm_is_registered():
    name = 'shadow_combined_q8590_low_s300_c1000_8095'
    assert name in watchdog.PROCS
    assert name in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert argv[argv.index('--max-event') + 1] == '1000'
    assert argv[argv.index('--q-min-leg') + 1] == '0.85'
    assert argv[argv.index('--q-max-leg') + 1] == '0.90'
    assert argv[argv.index('--low-size') + 1] == '300'
    assert argv[argv.index('--low-min-edge') + 1] == '0.03'


def test_low24_48_hedge_twin_is_registered():
    name = 'shadow_low24_48_8085_h2_8095'
    assert name in watchdog.PROCS
    assert name in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert argv[argv.index('--min-edge') + 1] == '0.02'
    assert '--hedge-yes' in argv
    base = watchdog.PROCS['shadow_low24_48_8085_8095'][1]

    def strip(argv):
        out, i = [], 0
        while i < len(argv):
            if argv[i] == '--state-dir':
                i += 2
                continue
            if argv[i] == '--hedge-yes':
                i += 1
                continue
            if argv[i] == '--min-edge':
                i += 2
                continue
            out.append(argv[i])
            i += 1
        return out

    assert strip(argv) == strip(base), 'low hedge twin must differ only by hedge flags'


def test_low24_48_hedge_s30_is_registered():
    name = 'shadow_low24_48_8085_h2_s30_8095'
    assert name in watchdog.PROCS
    assert name in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert argv[argv.index('--size') + 1] == '30'
    assert argv[argv.index('--fav-size') + 1] == '30'
    assert argv[argv.index('--min-edge') + 1] == '0.02'
    assert '--hedge-yes' in argv
    base = watchdog.PROCS['shadow_low24_48_8085_h2_8095'][1]

    def strip(argv):
        out, i = [], 0
        while i < len(argv):
            if argv[i] == '--state-dir':
                i += 2
                continue
            out.append(argv[i])
            i += 1
        return out

    assert strip(argv) != strip(base)
    assert argv[argv.index('--size') + 1] == '30'
    assert base[base.index('--size') + 1] == '20'


def test_low24_48_hedge_s100_is_registered():
    name = 'shadow_low24_48_8085_h2_s100_8095'
    assert name in watchdog.PROCS
    assert name in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert argv[argv.index('--size') + 1] == '100'
    assert argv[argv.index('--fav-size') + 1] == '100'
    assert argv[argv.index('--max-exposure') + 1] == '7500'
    assert argv[argv.index('--min-edge') + 1] == '0.02'
    assert '--hedge-yes' in argv


def test_combined_arm_is_registered():
    name = 'shadow_combined_q200h2_low_s100_8095'
    assert name in watchdog.PROCS
    assert name in watchdog.ACTIVE_DAEMONS
    assert watchdog.FORWARD_H12[name] == f'data/{name}'
    argv = watchdog.PROCS[name][1]
    assert argv[1] == 'scripts/combined_shadow.py'
    assert argv[argv.index('--max-exposure') + 1] == '7500'
    assert argv[argv.index('--max-event') + 1] == '500'
    assert argv[argv.index('--max-quotes') + 1] == '300'
    assert argv[argv.index('--settle-fetch-cycles') + 1] == '40'


def test_all_h12_arm_configs_are_pinned():
    expected = {
        'shadow_h12j100_8095': ('100', '0.95', '50', None, None),
        'shadow_h12j20_8095': ('20', '0.95', '10', None, None),
        'shadow_h12s4j300_8095': ('300', '0.95', '100', None, None),
        'shadow_h12s4j300c500_8095': ('300', '0.95', '100', None, '500'),
        'shadow_h12s4j300m3c500_8095': ('300', '0.95', '100', '3', '500'),
        'shadow_h12s4j200m3c500_8095': ('200', '0.95', '67', '3', '500'),
        'shadow_h12s4j200m3c500_8090': ('200', '0.90', None, '3', '500'),
        'shadow_h12q200m3c500_8095': ('200', '0.95', '67', '3', '500'),
        'shadow_h12q200m3c500d100_8095': ('200', '0.95', '67', '3', '500'),
        'shadow_h12q200m3c500h3_8095': ('200', '0.95', '67', '3', '500'),
        'shadow_h12q200m3c500h2_8095': ('200', '0.95', '67', '3', '500'),
        'shadow_low24_48_8085_8095': ('20', '0.85', None, '24', '500'),
        'shadow_low24_48_8085_h2_8095': ('20', '0.85', None, '24', '500'),
        'shadow_low24_48_8085_h2_s30_8095': ('30', '0.85', None, '24', '500'),
        'shadow_low24_48_8085_h2_s100_8095': ('100', '0.85', None, '24', '500'),
        'shadow_combined_q200h2_low_s100_8095': (None, None, None, None, None),
        'shadow_combined_q200h2_low_m3_s150_8095': (None, None, None, None, None),
        'shadow_combined_q200_8090_low_m3_s150_8095': (None, None, None, None, None),
            'shadow_combined_q200h2_low_s300_c1000_8095': (None, None, None, None, None),
            'shadow_combined_q200_8090_low_s300_c1000_8095': (None, None, None, None, None),
            'shadow_combined_q8590_low_s300_c1000_8095': (None, None, None, None, None),
            'shadow_combined_q8590_low_s300_c1000_q25_lowfirst_8095': (None, None, None, None, None),
            'shadow_combined_q8590_low_s300_c1000_q200_lowfirst_8095': (None, None, None, None, None),
            'shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095': (None, None, None, None, None),
            'shadow_combined_q3tier_b10_low_s300_c1000_lowfirst_8095': (None, None, None, None, None),
            'shadow_combined_q3tier_b5_low_s300_c1000_lowfirst_8095': (None, None, None, None, None),
            'shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095': (None, None, None, None, None),
            'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095': (None, None, None, None, None),
        'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095': (None, None, None, None, None),
        'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095': (None, None, None, None, None),
        'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095': (None, None, None, None, None),
        'shadow_combined_lowonly_m3_s250_atcap3c_8095': (None, None, None, None, None),
        'shadow_combined_cap1000_q25_low20_atcap3c_8095': (None, None, None, None, None),
        'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095': (None, None, None, None, None),
    }
    assert set(expected) == set(watchdog.FORWARD_H12)
    assert set(watchdog.FORWARD_H12) <= set(watchdog.ACTIVE_DAEMONS), \
        'a forward h12 arm is missing from the production supervision set'
    assert {'shadow_h8l3j20_8095', 'shadow_h8l3j100_8095',
            'shadow_h8tier_8090_9095', 'shadow_h8l3f50_8095',
            'shadow_h8l3f100_8095', 'shadow_h8l3f20_8095'} <= set(watchdog.ACTIVE_DAEMONS), \
        'a forward3 arm is missing from the production supervision set'
    for name, (size, max_leg, premium, min_hours, event_cap) in expected.items():
        argv = watchdog.PROCS[name][1]
        if name.startswith('shadow_combined_'):
            assert argv[1] == 'scripts/combined_shadow.py'
            if name == 'shadow_combined_cap1000_q25_low20_atcap3c_8095':
                assert argv[argv.index('--max-quotes') + 1] == '75'
                expected_cap = '67'
                assert argv[argv.index('--max-exposure') + 1] == '1000'
                assert argv[argv.index('--q-base-size') + 1] == '25'
                assert argv[argv.index('--q-fav-size') + 1] == '25'
                assert argv[argv.index('--q-fav-size-min') + 1] == '0.80'
                assert argv[argv.index('--q-premium-size') + 1] == '10'
                assert argv[argv.index('--q-tail-size') + 1] == '5'
                assert argv[argv.index('--q-min-leg') + 1] == '0.80'
                assert argv[argv.index('--q-max-leg') + 1] == '0.95'
                assert argv[argv.index('--q-min-hours') + 1] == '3'
                assert argv[argv.index('--q-max-hours') + 1] == '12'
                assert argv[argv.index('--sleeve-priority') + 1] == 'low-q'
                assert argv[argv.index('--low-size') + 1] == '20'
                assert argv[argv.index('--low-min-edge') + 1] == '0.03'
                assert '--low-pair-at-cap' in argv
            else:
                assert argv[argv.index('--max-quotes') + 1] == '300'
                expected_cap = '1000' if '_c1000_' in name else '500'
            assert argv[argv.index('--max-event') + 1] == expected_cap
            if name == 'shadow_combined_q8892_low_s300_c1000_q200_lowfirst_8095':
                assert argv[argv.index('--q-min-leg') + 1] == '0.88'
                assert argv[argv.index('--q-max-leg') + 1] == '0.92'
                assert argv[argv.index('--sleeve-priority') + 1] == 'low-q'
                assert argv[argv.index('--low-min-edge') + 1] == '0.03'
            if name == 'shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095':
                assert argv[argv.index('--q-base-size') + 1] == '5'
                assert argv[argv.index('--q-fav-size') + 1] == '200'
                assert argv[argv.index('--q-fav-size-min') + 1] == '0.88'
                assert argv[argv.index('--q-premium-size') + 1] == '67'
                assert argv[argv.index('--q-premium-size-min') + 1] == '0.90'
                assert argv[argv.index('--q-tail-size') + 1] == '5'
                assert argv[argv.index('--q-tail-size-min') + 1] == '0.92'
                assert argv[argv.index('--q-min-leg') + 1] == '0.85'
                assert argv[argv.index('--q-max-leg') + 1] == '0.95'
                assert argv[argv.index('--q-min-hours') + 1] == '3'
                assert argv[argv.index('--q-max-hours') + 1] == '12'
                assert argv[argv.index('--sleeve-priority') + 1] == 'low-q'
                assert argv[argv.index('--low-size') + 1] == '150'
                assert argv[argv.index('--low-min-edge') + 1] == '0.03'
            if name == 'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095':
                assert argv[argv.index('--low-size') + 1] == '200'
                assert argv[argv.index('--low-min-edge') + 1] == '0.03'
                assert argv[argv.index('--queue-mult') + 1] == '2.0'
                assert argv[argv.index('--q-tail-size') + 1] == '5'
                assert argv[argv.index('--sleeve-priority') + 1] == 'low-q'
            if name == 'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095':
                assert argv[argv.index('--low-size') + 1] == '250'
                assert argv[argv.index('--low-min-edge') + 1] == '0.03'
                assert argv[argv.index('--queue-mult') + 1] == '2.0'
                assert argv[argv.index('--q-tail-size') + 1] == '5'
                assert argv[argv.index('--sleeve-priority') + 1] == 'low-q'
            if name == 'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095':
                assert argv[argv.index('--low-size') + 1] == '250'
                assert argv[argv.index('--low-min-edge') + 1] == '0.03'
                assert argv[argv.index('--queue-mult') + 1] == '2.0'
                assert argv[argv.index('--q-tail-size') + 1] == '5'
                assert argv[argv.index('--sleeve-priority') + 1] == 'low-q'
                assert '--low-pair-at-cap' in argv
                assert argv[argv.index('--low-pair-min-edge') + 1] == '0.03'
            if name == 'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095':
                assert argv[argv.index('--low-size') + 1] == '300'
                assert argv[argv.index('--low-min-edge') + 1] == '0.03'
                assert argv[argv.index('--queue-mult') + 1] == '2.0'
                assert argv[argv.index('--q-tail-size') + 1] == '5'
                assert argv[argv.index('--sleeve-priority') + 1] == 'low-q'
            if name.startswith('shadow_combined_q3tier_b'):
                base = '10' if '_b10_' in name else '5'
                assert argv[argv.index('--q-base-size') + 1] == base
                assert argv[argv.index('--q-fav-size') + 1] == '200'
                assert argv[argv.index('--q-fav-size-min') + 1] == '0.88'
                assert argv[argv.index('--q-min-leg') + 1] == '0.85'
                assert argv[argv.index('--q-max-leg') + 1] == '0.92'
                assert argv[argv.index('--q-min-hours') + 1] == '3'
                assert argv[argv.index('--q-max-hours') + 1] == '12'
                assert argv[argv.index('--sleeve-priority') + 1] == 'low-q'
                assert argv[argv.index('--low-size') + 1] == '300'
                assert argv[argv.index('--low-min-edge') + 1] == '0.03'
            continue
        def val(flag):
            return argv[argv.index(flag) + 1] if flag in argv else None
        assert val('--size') == size, (name, 'size')
        assert val('--max-leg-price') == max_leg, (name, 'max-leg')
        assert val('--premium-size') == premium, (name, 'premium')
        assert val('--min-hours-to-end') == min_hours, (name, 'min-hours')
        assert val('--max-event-exposure') == event_cap, (name, 'event-cap')
        want_max_hours = '48' if name in ('shadow_low24_48_8085_8095',
                                          'shadow_low24_48_8085_h2_8095',
                                          'shadow_low24_48_8085_h2_s30_8095',
                                          'shadow_low24_48_8085_h2_s100_8095') else '12'
        assert val('--max-hours-to-end') == want_max_hours, (name, 'max-hours')
        if name in ('shadow_low24_48_8085_8095',
                    'shadow_low24_48_8085_h2_8095',
                    'shadow_low24_48_8085_h2_s30_8095'):
            assert val('--max-exposure') == '3000', (name, 'exposure')
            assert val('--stable-3h') is None, (name, 'stable')
        elif name == 'shadow_low24_48_8085_h2_s100_8095':
            assert val('--max-exposure') == '7500', (name, 'exposure')
            assert val('--stable-3h') is None, (name, 'stable')
        else:
            assert val('--max-exposure') == '7500', (name, 'exposure')
            assert val('--stable-3h') == '0.03', (name, 'stable')
        assert val('--ladder') == '3', (name, 'ladder')
        assert val('--book-keep') == '300', (name, 'book-keep')
        assert val('--cycle') == '30', (name, 'cycle')
    d100 = watchdog.PROCS['shadow_h12q200m3c500d100_8095'][1]
    assert d100[d100.index('--max-touch-depth') + 1] == '100'
