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
            # A polluted legacy file must not leak fake ids to consumers.
            with open(pmlib._RESOLVED_CACHE, 'w') as fh:
                json.dump({'0xwinner': {'yes': True, 'no': False},
                           valid: {'yes': False, 'no': True}}, fh)
            assert pmlib.resolved_cache() == {
                valid: {'yes': False, 'no': True}}
        finally:
            pmlib._RESOLVED_CACHE = real_cache_path
        print("resolution cache rejects fake ids     : OK")

    print("\nALL PMLIB FETCH TESTS PASSED")


if __name__ == '__main__':
    main()
