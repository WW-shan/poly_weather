#!/usr/bin/env python3
"""Offline regression for pmlib.fetch robustness (FINDINGS 74).

The `smart-search` fallback fetcher is OPTIONAL on this host.  A single
transient SOCKS-proxy failure used to reach the missing binary, raise
FileNotFoundError out of fetch(), and kill post_settle mid-watch (the
watchdog could only restart it into the same crash).  fetch() must instead
degrade to "failed" and retry, and the fallback must never raise.

Run: python3 scripts/test_pmlib_fetch.py
"""
import json, os, sys, time, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import subprocess as sp
import pmlib


def test_loads_rejects_duplicate_keys_and_nonfinite_tokens():
    assert pmlib._loads('{"ok": 1, "nested": {"x": 2}}') == {
        'ok': 1, 'nested': {'x': 2}}
    for raw in ('{"a": 1, "a": 2}', '{"a": NaN}', '{"a": Infinity}',
                '{"a": -Infinity}'):
        try:
            pmlib._loads(raw)
        except ValueError:
            pass
        else:
            raise AssertionError(f'strict parser accepted {raw!r}')
    # The legacy invalid-escape repair remains available, but the repaired
    # document is still checked for duplicates and non-finite values.
    assert pmlib._loads(r'{"path": "C:\Users"}') == {'path': r'C:\Users'}


def test_weather_cache_publishes_atomically(tmp_path, monkeypatch):
    import weather

    seen = []

    class Resp:
        returncode = 0
        stdout = b'{"ok": true, "hourly": {"time": []}}'

    def run(cmd, **kw):
        seen.append(cmd)
        return Resp()

    monkeypatch.setattr(weather.subprocess, 'run', run)
    out = tmp_path / 'fc.json'
    assert weather.http_json('http://example.invalid/fc', str(out)) == {
        'ok': True, 'hourly': {'time': []}}
    assert json.load(open(out)) == {'ok': True, 'hourly': {'time': []}}
    assert not list(tmp_path.glob('*.tmp'))
    assert '-f' in seen[0], seen[0]

    monkeypatch.setattr(weather, 'WDIR', str(tmp_path))
    monkeypatch.setattr(weather.subprocess, 'run', lambda *a, **k: type(
        'M', (), {'returncode': 0, 'stdout': b'[{"temp": 1}]'})())
    assert weather.fetch_metar('TEST', max_age=0) == [{'temp': 1}]
    assert json.load(open(tmp_path / 'metar_TEST.json')) == [{'temp': 1}]
    assert not list(tmp_path.glob('*.tmp'))


def main():
    d = tempfile.mkdtemp(prefix='pmlib_test_')
    out = os.path.join(d, 'resp.json')
    pmlib._BREAKER.update(fails=0, until=0.0)

    # 1) missing binary -> False, no exception
    real_run = sp.run
    sp.run = lambda *a, **k: (_ for _ in ()).throw(
        FileNotFoundError(2, 'No such file or directory', 'smart-search'))
    try:
        assert pmlib._via_smartsearch('http://x', out) is False
    finally:
        sp.run = real_run
    print("via_smartsearch missing binary       : OK (False, no raise)")

    # 1b) a hanging fallback must time out, not block the daemon forever
    sp.run = lambda *a, **k: (_ for _ in ()).throw(
        sp.TimeoutExpired(cmd='smart-search', timeout=1))
    try:
        assert pmlib._via_smartsearch('http://x', out, timeout=1) is False
    finally:
        sp.run = real_run
    print("via_smartsearch timeout              : OK (False, no raise)")

    # 1c) _curl must publish atomically and reject API-error JSON before it
    #     can become a cache entry.  This closes the window where a retrying
    #     process is killed after writing an error body.
    real_run = sp.run
    seen_cmds = []
    class _CurlResp:
        returncode = 0
        stdout = b'{"ok": 1}'
    def _ok_run(cmd, **kw):
        seen_cmds.append(cmd)
        return _CurlResp()
    sp.run = _ok_run
    curl_out = out + '.curl'
    try:
        assert pmlib._curl('http://example.invalid/ok', curl_out) is True
        assert '-f' in seen_cmds[0], seen_cmds[0]
        assert json.load(open(curl_out)) == {'ok': 1}
        assert not list(__import__('glob').glob(curl_out + '.*.tmp'))
        class _CurlErr:
            returncode = 0
            stdout = b'{"error": "No orderbook exists"}'
        sp.run = lambda *a, **k: _CurlErr()
        err_out = out + '.curl.err'
        assert pmlib._curl('http://example.invalid/err', err_out) is False
        assert not os.path.exists(err_out)
    finally:
        sp.run = real_run
    print("_curl atomic + error rejection       : OK")

    # 1d) smart-search can exit non-zero after creating an output file; that
    #     partial file must not be promoted to the cache.
    def _ss_fail(cmd, **kw):
        path = cmd[cmd.index('--output') + 1]
        open(path, 'w').write('{"partial": true}')
        return type('R', (), {'returncode': 7})()
    sp.run = _ss_fail
    ss_out = out + '.ss'
    try:
        assert pmlib._via_smartsearch('http://example.invalid/ss', ss_out) is False
        assert not os.path.exists(ss_out)
        assert not list(__import__('glob').glob(ss_out + '.*.tmp'))
    finally:
        sp.run = real_run
    print("smart-search nonzero exit rejected   : OK")

    # 2) both fetch paths failing -> fetch() returns None after `tries` attempts
    calls = []
    real_curl, real_ss = pmlib._curl, pmlib._via_smartsearch
    pmlib._curl = lambda url, out, post=None, timeout=30: (calls.append(1), False)[1]
    def boom(url, out):
        raise FileNotFoundError(2, 'No such file or directory', 'smart-search')
    pmlib._via_smartsearch = boom
    try:
        r = pmlib.fetch('http://example.invalid/x', out=out, tries=2, pause=0.01)
    finally:
        pmlib._curl, pmlib._via_smartsearch = real_curl, real_ss
    assert r is None, r
    assert len(calls) == 2, len(calls)
    assert not os.path.exists(out), 'failed fetch left an invalid cache file'
    print("fetch degrades to None, retries      : OK (2 tries, no raise)")

    # 2b) a non-empty but invalid body (404 HTML) must not remain as a cache
    # entry after the retry budget is exhausted.
    def html_curl(url, path, post=None, timeout=30):
        open(path, 'w').write('<html>404 Not Found</html>')
        return True
    pmlib._curl = html_curl
    pmlib._via_smartsearch = lambda url, path, **kw: False
    bad = out + '.html'
    try:
        assert pmlib.fetch('http://example.invalid/html', out=bad,
                           tries=2, pause=0.01) is None
        assert not os.path.exists(bad), 'invalid 404 body was cached as JSON'
    finally:
        pmlib._curl, pmlib._via_smartsearch = real_curl, real_ss
    print("invalid response body removed        : OK")

    # 2c) A syntactically valid API-error object (HTTP 200) is still a failed
    #     fetch: it must never be returned or left behind as a cache entry.
    pmlib._BREAKER.update(fails=0, until=0.0)
    def error_curl(url, path, post=None, timeout=30):
        open(path, 'w').write('{"error": "No orderbook exists for the requested token id"}')
        return True
    pmlib._curl = error_curl
    pmlib._via_smartsearch = lambda url, path, **kw: False
    bad = out + '.apierr'
    try:
        assert pmlib.fetch('http://example.invalid/api-error', out=bad,
                           tries=2, pause=0.01) is None
        assert not os.path.exists(bad), 'API-error JSON was cached as a success'
        assert pmlib.is_error_payload({'error': True, 'reason': 'overloaded'})
        assert pmlib.is_error_payload({'success': False})
        assert pmlib.is_error_payload({'status': 503})
        assert not pmlib.is_error_payload({'error': None})
        assert not pmlib.is_error_payload({'ok': 1})
    finally:
        pmlib._curl, pmlib._via_smartsearch = real_curl, real_ss
    print("API-error JSON rejected              : OK")

    # 2d) A pre-existing API-error cache entry is removed before refetching.
    pmlib._BREAKER.update(fails=0, until=0.0)
    with open(out + '.olderr', 'w') as fh:
        fh.write('{"error": true, "reason": "The service is overloaded"}')
    pmlib._curl = lambda url, path, post=None, timeout=30: False
    pmlib._via_smartsearch = lambda url, path, **kw: False
    try:
        assert pmlib.fetch('http://example.invalid/old-error',
                           out=out + '.olderr', tries=1, pause=0.01) is None
        assert not os.path.exists(out + '.olderr'), 'stale API-error cache survived'
    finally:
        pmlib._curl, pmlib._via_smartsearch = real_curl, real_ss
        pmlib._BREAKER.update(fails=0, until=0.0)
    print("stale API-error cache removed        : OK")

    # 2e) weather.http_json has the same failure mode: an overloaded service
    #     response must not become a forecast cache entry.
    import weather
    real_weather_run = weather.subprocess.run
    class _Resp:
        returncode = 0
        stdout = b'{"error": true, "reason": "The service is overloaded"}'
    weather.subprocess.run = lambda *a, **k: _Resp()
    wx = out + '.weather'
    try:
        assert weather.http_json('http://example.invalid/fc', wx) is None
        assert not os.path.exists(wx), 'weather error response was cached'
        with open(wx, 'w') as fh:
            fh.write('{"error": true, "reason": "The service is overloaded"}')
        assert weather.http_json('http://example.invalid/fc', wx) is None
        assert not os.path.exists(wx), 'stale weather error cache survived'
        with open(wx, 'w') as fh:
            json.dump({'ok': True, 'hourly': {'time': []}}, fh)
        assert weather.http_json('http://example.invalid/fc', wx, force=True) is None
        assert json.load(open(wx)) == {'ok': True, 'hourly': {'time': []}}, (
            'failed forced refresh must not replace the last good cache')
    finally:
        weather.subprocess.run = real_weather_run
    print("weather error response rejected      : OK")

    # 3) proxy path succeeding -> parsed JSON, fallback not consulted
    real_curl = pmlib._curl
    def ok_curl(url, out, post=None, timeout=30):
        open(out, 'w').write('{"ok": 1}')
        return True
    pmlib._curl = ok_curl
    pmlib._via_smartsearch = boom
    try:
        r = pmlib.fetch('http://example.invalid/y', out=out + '.2', tries=2, pause=0.01)
    finally:
        pmlib._curl, pmlib._via_smartsearch = real_curl, real_ss
    assert r == {'ok': 1}, r
    print("proxy path success short-circuits    : OK")

    # 4) circuit breaker: after _BREAK_AFTER consecutive failed fetches the
    #    next calls short-circuit (no attempt) until the cooldown expires; a
    #    success resets the failure counter.  This is what keeps a daemon
    #    responsive while the network/proxy is wedged (FINDINGS §79).
    pmlib._BREAKER.update(fails=0, until=0.0)
    attempts = []
    pmlib._curl = lambda url, out, post=None, timeout=30: (attempts.append(1), False)[1]
    pmlib._via_smartsearch = boom
    try:
        for _ in range(pmlib._BREAK_AFTER):
            assert pmlib.fetch('http://example.invalid/z', out=out + '.3',
                               tries=1, pause=0.01) is None
        assert pmlib._BREAKER['until'] > 0, pmlib._BREAKER
        n_before = len(attempts)
        assert pmlib.fetch('http://example.invalid/z2', out=out + '.4',
                           tries=1, pause=0.01) is None
        assert len(attempts) == n_before, (len(attempts), n_before)   # no attempt
        print("breaker trips after consecutive fails: OK (no attempt while open)")

        assert pmlib.breaker_cooldown() > 0, 'open breaker must report cooldown'
        pmlib._BREAKER['until'] = 0.0        # cooldown expiry -> probes resume
        assert pmlib.breaker_cooldown() == 0, 'closed breaker must report 0'
        pmlib.fetch('http://example.invalid/z3', out=out + '.5', tries=1, pause=0.01)
        assert len(attempts) > n_before, len(attempts)

        def ok_curl(url, out, post=None, timeout=30):
            open(out, 'w').write('{"ok": 1}')
            return True
        pmlib._curl = ok_curl
        assert pmlib.fetch('http://example.invalid/z4', out=out + '.6',
                           tries=1, pause=0.01) == {'ok': 1}
        assert pmlib._BREAKER['fails'] == 0 and pmlib._BREAKER['until'] == 0.0
        print("success resets breaker counter      : OK")
    finally:
        pmlib._curl, pmlib._via_smartsearch = real_curl, real_ss
        pmlib._BREAKER.update(fails=0, until=0.0)

    # ttl: a cached copy younger than ttl is reused even with force=True,
    # while a stale one must be refetched (slow 5-6 MB gamma pages)
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, 'x.json')
        open(out, 'w').write('{"v": 1}')
        calls = []
        real_curl, real_ss = pmlib._curl, pmlib._via_smartsearch
        pmlib._curl = lambda url, path, **kw: (calls.append(url), open(path, 'w').write('{"v": 2}'), True)[2]
        pmlib._via_smartsearch = lambda url, path, **kw: False
        try:
            got = pmlib.fetch('https://x/y', out=out, force=True, ttl=60)
            assert got == {'v': 1} and not calls, (got, calls)
            os.utime(out, (time.time() - 120, time.time() - 120))
            got = pmlib.fetch('https://x/y', out=out, force=True, ttl=60)
            assert got == {'v': 2} and calls == ['https://x/y'], (got, calls)
        finally:
            pmlib._curl, pmlib._via_smartsearch = real_curl, real_ss
    print("ttl cache (fresh reuse/stale refetch): OK")

    # Resolution cache writes must accept only real 32-byte condition ids.
    # Tests historically called remember_resolution() with synthetic ids such
    # as '0xwinner', overwriting the live cache with fake entries.
    with tempfile.TemporaryDirectory() as d:
        real_cache_path = pmlib._RESOLVED_CACHE
        pmlib._RESOLVED_CACHE = os.path.join(d, 'settled_cache.json')
        try:
            pmlib.remember_resolution('0xwinner', {'yes': True, 'no': False})
            assert not os.path.exists(pmlib._RESOLVED_CACHE), 'fake id was written'
            valid = '0x' + 'a' * 64
            pmlib.remember_resolution(valid, {'yes': True, 'no': False})
            assert json.load(open(pmlib._RESOLVED_CACHE)) == {
                valid: {'yes': True, 'no': False}}
            with open(pmlib._RESOLVED_CACHE, 'w') as fh:
                json.dump({valid: {'yes': 'false', 'no': 'true'}}, fh)
            assert pmlib.resolved_cache() == {}
            pmlib.remember_resolution(valid, {'yes': 'true', 'no': False})
            assert json.load(open(pmlib._RESOLVED_CACHE)) == {
                valid: {'yes': 'false', 'no': 'true'}}
            # A polluted legacy file must not leak fake ids to consumers.
            with open(pmlib._RESOLVED_CACHE, 'w') as fh:
                json.dump({'0xwinner': {'yes': True, 'no': False},
                           valid: {'yes': False, 'no': True}}, fh)
            assert pmlib.resolved_cache() == {
                valid: {'yes': False, 'no': True}}
            # Never overwrite an existing definite winner under a race.
            pmlib.remember_resolution(valid, {'yes': True, 'no': False})
            assert pmlib.resolved_cache()[valid] == {
                'yes': False, 'no': True}
        finally:
            pmlib._RESOLVED_CACHE = real_cache_path
        print("resolution cache rejects fake ids     : OK")

    print("\nALL PMLIB FETCH TESTS PASSED")


if __name__ == '__main__':
    main()


def test_force_refresh_failure_preserves_previous_cache(tmp_path, monkeypatch):
    out = tmp_path / 'cache.json'
    out.write_text('{"v": 1}')
    pmlib._BREAKER.update(fails=0, until=0.0)
    monkeypatch.setattr(pmlib, '_curl', lambda *a, **k: False)
    monkeypatch.setattr(pmlib, '_via_smartsearch', lambda *a, **k: False)
    assert pmlib.fetch('https://x/refresh', out=str(out), force=True,
                       tries=1, pause=0) is None
    assert json.loads(out.read_text()) == {'v': 1}


def test_force_refresh_does_not_parse_an_old_cache(tmp_path, monkeypatch):
    out = tmp_path / 'cache.json'
    out.write_text('{"old": true}')
    seen = []
    real_loads = pmlib._loads

    def loads(raw):
        seen.append(raw)
        if '"old"' in raw:
            raise AssertionError('force refresh parsed the superseded cache')
        return real_loads(raw)

    def curl(_url, path, **kwargs):
        open(path, 'w').write('{"new": true}')
        return True

    monkeypatch.setattr(pmlib, '_loads', loads)
    monkeypatch.setattr(pmlib, '_curl', curl)
    monkeypatch.setattr(pmlib, '_via_smartsearch', lambda *a, **k: False)
    assert pmlib.fetch('https://x/refresh', out=str(out), force=True,
                       tries=1, pause=0) == {'new': True}
    assert seen and all('"old"' not in raw for raw in seen)


def test_curl_has_os_level_timeout_and_degrades_to_false(tmp_path, monkeypatch):
    """A hung curl process must not defeat the caller's timeout budget."""
    seen = {}

    def hang(cmd, **kwargs):
        seen.update(kwargs)
        raise sp.TimeoutExpired(cmd=cmd, timeout=kwargs.get('timeout'))

    monkeypatch.setattr(pmlib.subprocess, 'run', hang)
    out = tmp_path / 'hung.json'
    assert pmlib._curl('https://example.invalid/hang', str(out),
                       timeout=3) is False
    assert seen['timeout'] == 8.0, seen
    assert not out.exists()


def test_resolution_backfill_process_timeout_is_fail_closed(monkeypatch):
    import fetch_resolutions

    def hang(*args, **kwargs):
        raise sp.TimeoutExpired(cmd=args[0], timeout=kwargs.get('timeout'))

    monkeypatch.setattr(fetch_resolutions.subprocess, 'run', hang)
    cond, winner, status = fetch_resolutions.fetch_winner('0x' + 'a' * 64,
                                                           tries=1)
    assert cond == '0x' + 'a' * 64
    assert winner is None and status == 'error'


def test_utc_epoch_accepts_fractional_and_offset_timestamps():
    assert pmlib.utc_epoch('2026-10-01T00:00:00Z') == 1790812800
    assert pmlib.utc_epoch('2026-10-01T00:00:00.500Z') == 1790812800.5
    assert pmlib.utc_epoch('2026-10-01T08:00:00+08:00') == 1790812800


def test_fetch_can_bypass_open_breaker_without_incrementing_it(
        monkeypatch, tmp_path):
    pmlib._BREAKER.update(fails=2, until=time.time() + 60)
    calls = []
    monkeypatch.setattr(
        pmlib, '_curl',
        lambda *args, **kwargs: (calls.append(1), False)[1])
    monkeypatch.setattr(pmlib, '_via_smartsearch', lambda *args, **kwargs: False)
    try:
        result = pmlib.fetch(
            'http://example.invalid/book',
            out=str(tmp_path / 'book.json'), tries=1, pause=0,
            breaker=False)
        assert result is None
        assert len(calls) == 1
        assert pmlib._BREAKER['fails'] == 2
    finally:
        pmlib._BREAKER.update(fails=0, until=0.0)


def test_curl_uses_a_file_sink_for_large_response_bodies(monkeypatch, tmp_path):
    seen = []

    class Resp:
        returncode = 0
        stdout = b''

    def run(cmd, **kwargs):
        seen.append((cmd, kwargs))
        path = cmd[cmd.index('-o') + 1]
        open(path, 'w').write('{"ok": true}')
        return Resp()

    monkeypatch.setattr(pmlib.subprocess, 'run', run)
    out = tmp_path / 'large.json'
    assert pmlib._curl('https://example.invalid/large', str(out),
                       timeout=5) is True
    assert out.read_text() == '{"ok": true}'
    assert '-o' in seen[0][0] and seen[0][0][-1] == 'https://example.invalid/large'


def test_curl_requests_compressed_gamma_pages(monkeypatch, tmp_path):
    seen = []

    class Resp:
        returncode = 0
        stdout = b'{"ok": true}'

    def run(cmd, **kwargs):
        seen.append(cmd)
        return Resp()

    monkeypatch.setattr(pmlib.subprocess, 'run', run)
    out = tmp_path / 'gamma.json'

    assert pmlib._curl(
        'https://gamma-api.polymarket.com/events?limit=100',
        str(out), timeout=5) is True
    assert '--compressed' in seen[0], seen[0]
    assert json.loads(out.read_text()) == {'ok': True}
