"""Fail-closed weather cache and annotation regressions."""
import json
import threading
import time

import pytest

import weather


def test_city_table_adds_new_universe_cities(tmp_path, monkeypatch):
    (tmp_path / 'cities.json').write_text(json.dumps({'old': {'city': 'old'}}))
    monkeypatch.setattr(weather, 'WDIR', str(tmp_path))

    def fake_load(path):
        if path.endswith('cities.json'):
            return {'old': {'city': 'old'}}
        if path == 'data/tape/universe.json':
            return [
                {'event': 'highest-temperature-in-old-on-october-1-2026'},
                {'event': 'highest-temperature-in-new-on-october-2-2026'},
            ]
        raise AssertionError(path)

    seen = []

    def fake_geocode(slug):
        seen.append(slug)
        return {'city': slug, 'name': slug, 'lat': 1.0, 'lon': 2.0,
                'tz': 'UTC', 'cc': 'XX', 'pop': 1}

    written = []
    monkeypatch.setattr(weather, 'load_json_strict', fake_load)
    monkeypatch.setattr(weather, 'geocode', fake_geocode)
    monkeypatch.setattr(weather, 'atomic_write_json',
                        lambda path, value: written.append((path, value)))
    table = weather.city_table()
    assert set(table) == {'old', 'new'}
    assert seen == ['new']
    assert written and 'new' in written[0][1]


def test_geocode_retries_an_empty_result(tmp_path, monkeypatch):
    monkeypatch.setattr(weather, 'WDIR', str(tmp_path))
    calls = []

    def fake_http(url, out, force=False):
        calls.append(force)
        if len(calls) == 1:
            return {'results': []}
        return {'results': [dict(name='New City', latitude=1.0, longitude=2.0,
                                 timezone='UTC', country_code='XX', population=1)]}

    monkeypatch.setattr(weather, 'http_json', fake_http)
    got = weather.geocode('new-city')
    assert got['city'] == 'new-city'
    assert calls == [False, True]


def test_annotate_fails_closed_when_no_probabilities_are_available(
        monkeypatch, tmp_path):
    monkeypatch.setattr(weather, 'WDIR', str(tmp_path))
    monkeypatch.setattr(
        weather, 'load_json_strict',
        lambda path: [{'event': 'highest-temperature-in-old-on-october-1-2026',
                       'bucket': '20°C', 'slug': 'm', 'conditionId': 'c'}])
    monkeypatch.setattr(weather, 'city_table',
                        lambda: {'old': {'city': 'old', 'tz': 'UTC'}})
    monkeypatch.setattr(weather, 'load_bias', lambda: {})
    monkeypatch.setattr(weather, 'fetch_forecast', lambda city: None)
    monkeypatch.setattr(weather, 'fetch_metar', lambda icao: [])
    written = []
    monkeypatch.setattr(weather, 'atomic_write_json',
                        lambda path, value: written.append((path, value)))
    with pytest.raises(RuntimeError, match='weather annotation'):
        weather.annotate()
    assert written == []


def test_annotate_fails_closed_on_duplicate_condition_rows(monkeypatch, tmp_path):
    monkeypatch.setattr(weather, 'WDIR', str(tmp_path))
    row = {'event': 'highest-temperature-in-old-on-october-1-2026',
           'bucket': '20°C', 'slug': 'm', 'conditionId': 'c'}
    monkeypatch.setattr(weather, 'load_json_strict', lambda path: [row, dict(row)])
    monkeypatch.setattr(weather, 'city_table',
                        lambda: {'old': {'city': 'old', 'tz': 'UTC'}})
    monkeypatch.setattr(weather, 'load_bias', lambda: {})
    monkeypatch.setattr(weather, 'fetch_forecast', lambda city: {
        'daily': {'time': ['2026-10-01'],
                  'temperature_2m_max': [20.0],
                  'temperature_2m_min': [10.0]},
        'hourly': {'time': [], 'temperature_2m': []},
        'utc_offset_seconds': 0})
    monkeypatch.setattr(weather, 'fetch_metar', lambda icao: [])
    monkeypatch.setattr(weather, 'atomic_write_json',
                        lambda path, value: (_ for _ in ()).throw(
                            AssertionError('must not publish partial snapshot')))
    with pytest.raises(RuntimeError, match='weather annotation'):
        weather.annotate()


def test_append_pyes_ledger_waits_for_exclusive_lock(tmp_path):
    fcntl = pytest.importorskip('fcntl')
    path = tmp_path / 'pyes_ledger.jsonl'
    lock_path = str(path) + '.lock'
    with open(lock_path, 'a+') as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
        released = threading.Event()

        def release_lock():
            time.sleep(0.15)
            fcntl.flock(held.fileno(), fcntl.LOCK_UN)
            released.set()

        thread = threading.Thread(target=release_lock)
        thread.start()
        started = time.monotonic()
        try:
            weather._append_pyes_ledger(
                path, [dict(cond='c', p_yes=0.5, p_grid=None, p_none=None,
                            lead=1)], 123)
        finally:
            released.wait(1.0)
            thread.join()
        elapsed = time.monotonic() - started
    assert elapsed >= 0.10, elapsed
    assert json.loads(path.read_text()) == {
        'ts': 123, 'cond': 'c', 'p': 0.5, 'p_grid': None,
        'p_none': None, 'lead': 1}
