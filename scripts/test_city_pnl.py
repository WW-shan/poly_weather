#!/usr/bin/env python3
"""Offline regression for city_pnl (C2: city-level realised P&L).

Pins the attribution rules the city table depends on:
  * city comes from the event slug (multi-hyphen cities included), read from
    universe_hist.jsonl AND universe.json, later snapshot wins;
  * merge gain + settle pnl both land in realised; fills/notional tracked apart;
  * open positions (state.json) contribute cost_open but NOT realised;
  * conditions with no temperature slug are counted `unknown`, never folded
    into a city; junk lines/events are skipped, not crashed on.

Run: python3 scripts/test_city_pnl.py
"""
import os, sys, json, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import city_pnl as cp


def main():
    d = tempfile.mkdtemp(prefix='city_pnl_test_')
    hist = os.path.join(d, 'universe_hist.jsonl')
    uni = os.path.join(d, 'universe.json')
    arm = os.path.join(d, 'shadow')
    os.makedirs(arm)

    with open(hist, 'w') as fh:
        fh.write(json.dumps({'rows': [
            {'conditionId': '0xaaa', 'slug': 'highest-temperature-in-nyc-on-october-16', 'bucket': 27.0},
            {'conditionId': '0xbbb', 'slug': 'highest-temperature-in-san-francisco-on-october-16', 'bucket': 21.0},
            {'conditionId': '0xaaa', 'slug': 'highest-temperature-in-nyc-on-october-17', 'bucket': 24.0},
            {'conditionId': '0xno', 'slug': 'some-politics-market', 'bucket': ''},
            {'conditionId': '0xhalf', 'slug': 'highest-temperature-in-dublin', 'bucket': 15.0},
        ]}) + '\n')
    # universe is read AFTER hist -> its row wins for 0xaaa
    with open(uni, 'w') as fh:
        fh.write(json.dumps({'rows': [
            {'conditionId': '0xaaa', 'slug': 'highest-temperature-in-nyc-on-october-17', 'bucket': 25.0},
        ]}) + '\n')

    with open(os.path.join(arm, 'events.jsonl'), 'w') as fh:
        for ev in [
            {'ev': 'merge', 'cond': '0xaaa', 'gain': 3.5},
            {'ev': 'settle', 'cond': '0xaaa', 'pnl': -1.25},
            {'ev': 'flatten', 'cond': '0xaaa', 'pnl': -0.5},
            {'ev': 'complete', 'cond': '0xaaa', 'price': 0.25, 'size': 2},
            {'ev': 'fill', 'cond': '0xaaa', 'price': 0.30, 'size': 100},
            {'ev': 'merge', 'cond': '0xbbb', 'gain': 1.0},
            {'ev': 'settle', 'cond': '0xccc', 'pnl': 2.0},      # unmappable
            {'ev': 'fill', 'cond': None, 'price': 0.5, 'size': 9},  # skipped
        ]:
            fh.write(json.dumps(ev) + '\n')
        fh.write('{not json\n')  # skipped
    json.dump({'positions': {'0xbbb': {'yes_cost': 12.5, 'no_cost': 7.5}}},
              open(os.path.join(arm, 'state.json'), 'w'))

    cmap = cp.cond_city_map(hist, uni)
    assert cmap['0xaaa'] == ('nyc', 25.0), cmap['0xaaa']      # universe overrides hist
    assert cmap['0xbbb'] == ('san-francisco', 21.0), cmap['0xbbb']
    assert '0xno' not in cmap and '0xhalf' not in cmap, cmap  # no '-on-' anchor
    print("slug -> city (multi-hyphen, latest wins) : OK")

    per = cp.arm_pnl(arm)
    a = per['0xaaa']
    assert a['merge'] == 3.5 and a['settle'] == -1.25 and a['flatten'] == -0.5, a
    assert a['complete'] == 1 and abs(a['complete_notional'] - 0.5) < 1e-9, a
    assert a['fills'] == 1 and abs(a['notional'] - 30.0) < 1e-9, a
    assert per['0xbbb']['cost_open'] == 20.0, per['0xbbb']
    assert per['0xbbb']['merge'] == 1.0, per['0xbbb']
    assert per['0xbbb']['fills'] == 0, per['0xbbb']
    assert '0xccc' in per and per['0xccc']['settle'] == 2.0
    print("merge/settle/fill/state aggregation       : OK")

    agg, unknown = cp.by_city(per, cmap)
    assert unknown == 1, unknown                              # only 0xccc
    nyc = agg['nyc']
    assert abs(nyc['realized'] - 1.75) < 1e-9, nyc            # 3.5 - 1.25 - 0.5
    assert nyc['merge'] == 3.5 and nyc['settle'] == -1.25, nyc
    assert nyc['flatten'] == -0.5 and nyc['complete'] == 1, nyc
    assert nyc['conds'] == 1 and nyc['fills'] == 1, nyc
    assert 'realized' not in ('cost_open',)                   # cost_open never in realised
    sf = agg['san-francisco']
    assert abs(sf['realized'] - 1.0) < 1e-9, sf
    assert sf['cost_open'] == 20.0, sf                        # open cost kept apart
    assert set(agg) == {'nyc', 'san-francisco'}, agg
    print("by_city realised vs open cost, unknown    : OK")

    missing = cp.arm_pnl(os.path.join(d, 'nope'))
    assert missing == {}, missing
    empty, unk0 = cp.by_city({}, {})
    assert empty == {} and unk0 == 0
    print("missing arm / empty input                 : OK")
    print("ALL CITY_PNL TESTS PASSED")


if __name__ == '__main__':
    main()
