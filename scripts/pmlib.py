"""Polymarket data access layer.

All *.polymarket.com traffic goes through a local SOCKS5 proxy (default
127.0.0.1:10808) because the host network poisons/blackholes those domains.
Falls back to the `smart-search` proxy fetcher when the SOCKS proxy is down.

Responses are cached under data/raw/ keyed by a hash of the URL.
"""
import hashlib, json, os, re, subprocess, time

PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
CACHE = 'data/raw'
os.makedirs(CACHE, exist_ok=True)
INVALID = re.compile(r'(?<!\\)\\(?![\\/"bfnrtu])')


def _loads(raw):
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return json.loads(INVALID.sub(r'\\\\', raw))


def load_json(path):
    return _loads(open(path, encoding='utf-8').read())


def _curl(url, out, post=None, timeout=30):
    cmd = ['curl', '-s', '--max-time', str(timeout), '-x', PROXY,
           '-H', 'Accept: application/json']
    if post is not None:
        cmd += ['-X', 'POST', '-H', 'Content-Type: application/json', '--data', post]
    cmd += [url]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not r.stdout:
        return False
    open(out, 'wb').write(r.stdout)
    return True


def _via_smartsearch(url, out):
    subprocess.run(['smart-search', 'fetch', url, '--format', 'content', '--output', out],
                   capture_output=True, text=True)
    return os.path.exists(out) and os.path.getsize(out) > 2


def fetch(url, out=None, post=None, tries=3, pause=1.0, force=False, timeout=30):
    """Return parsed JSON for `url`, cached. `post` = JSON body for POST."""
    if out is None:
        key = hashlib.sha1((url + (post or '')).encode()).hexdigest()[:16]
        out = os.path.join(CACHE, key + '.json')
    if os.path.exists(out) and os.path.getsize(out) > 2 and not force:
        try:
            return _loads(open(out, encoding='utf-8').read())
        except Exception:
            pass
    for i in range(tries):
        if os.path.exists(out):
            try: os.remove(out)
            except OSError: pass
        ok = _curl(url, out, post=post, timeout=timeout) or _via_smartsearch(url, out)
        if ok:
            try:
                return _loads(open(out, encoding='utf-8').read())
            except Exception:
                pass
        time.sleep(pause * (i + 1))
    return None
