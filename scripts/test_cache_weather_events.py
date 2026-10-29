"""Fail-closed pagination tests for the weather event membership cache."""
import pytest

import cache_weather_events as cwe


def test_collect_fails_on_page_fetch_error(monkeypatch):
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            return [{'slug': f'highest-temperature-in-a{i}-on-october-1-2026',
                     'markets': [{'conditionId': '0x' + str(i)} for i in range(5)]}
                    for i in range(100)]
        return None

    monkeypatch.setattr(cwe, 'fetch', fake_fetch)
    with pytest.raises(RuntimeError, match='page'):
        cwe.collect('2026-10-01T00:00:00Z', '2026-10-02T00:00:00Z')


def test_collect_fails_when_max_pages_truncates(monkeypatch):
    event = {'slug': 'highest-temperature-in-a-on-october-1-2026',
             'markets': [{'conditionId': '0x' + str(i)} for i in range(5)]}
    monkeypatch.setattr(cwe, 'fetch', lambda *a, **k: [event] * 100)
    with pytest.raises(RuntimeError, match='max pages'):
        cwe.collect('2026-10-01T00:00:00Z', '2026-10-02T00:00:00Z',
                    max_pages=2)
