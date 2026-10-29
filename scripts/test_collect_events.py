"""Regression tests for the one-shot Gamma event collector."""
import json

import pytest

import collect_events


def test_partial_pagination_preserves_previous_aggregate(tmp_path, monkeypatch):
    out = tmp_path / 'events.json'
    out.write_text('{"old": true}\n')
    calls = []

    def fake_fetch(url, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return [{'slug': f'e{i}'} for i in range(100)]
        return None

    monkeypatch.setattr(collect_events, 'fetch', fake_fetch)
    with pytest.raises(RuntimeError, match='page'):
        collect_events.collect(out_path=str(out))
    assert json.loads(out.read_text()) == {'old': True}
    assert calls and all(call.get('force') is True for call in calls)
