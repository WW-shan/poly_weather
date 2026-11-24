"""Polymarket data access layer.

All *.polymarket.com traffic goes through a local SOCKS5 proxy (default
127.0.0.1:10808) because the host network poisons/blackholes those domains.
Falls back to the `smart-search` proxy fetcher when the SOCKS proxy is down.

Responses are cached under data/raw/ keyed by a hash of the URL.
"""
import datetime as dt
import hashlib, json, math, os, re, subprocess, time, secrets

PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
CACHE = 'data/raw'
os.makedirs(CACHE, exist_ok=True)
INVALID = re.compile(r'(?<!\\)\\(?![\\/"bfnrtu])')


def _reject_constant(value):
    raise ValueError(f'non-finite JSON token {value}')


def _no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f'duplicate JSON key {key!r}')
        out[key] = value
    return out

# breaker state (per process): consecutive failed fetches -> cool-down window
_BREAK_AFTER = 3
_BREAK_SECONDS = 120
_BREAKER = {'fails': 0, 'until': 0.0}


def _loads(raw):
    try:
        return json.loads(raw, object_pairs_hook=_no_duplicate_keys,
                          parse_constant=_reject_constant)
    except json.JSONDecodeError:
        return json.loads(INVALID.sub(r'\\\\', raw),
                          object_pairs_hook=_no_duplicate_keys,
                          parse_constant=_reject_constant)


def _loads_strict(raw):
    """Parse JSON without the legacy invalid-escape repair fallback."""
    return json.loads(raw, object_pairs_hook=_no_duplicate_keys,
                      parse_constant=_reject_constant)


def canonical_json_sha256(value):
    """Stable SHA-256 over a JSON value, rejecting non-finite numbers."""
    raw = json.dumps(value, sort_keys=True, separators=(',', ':'),
                     allow_nan=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def load_json_strict(path):
    """Read one JSON document with duplicate-key/non-finite rejection."""
    with open(path, encoding='utf-8') as fh:
        return _loads_strict(fh.read())


def loads_strict(raw):
    """Parse a JSON string with duplicate-key/non-finite rejection."""
    return _loads_strict(raw)


def iter_jsonl(path, strict=False, require_object=False):
    """Yield ``(line_number, value)`` from a JSONL file.

    A writer may append a torn final line between the read and the next poll;
    only that exact in-flight case is tolerated.  A malformed complete line is
    never silently skipped when ``strict`` is true.  With ``strict=False`` the
    old tolerant behaviour is retained for legacy callers.
    """
    if not os.path.exists(path):
        return
    loader = _loads_strict if strict else _loads
    with open(path, 'rb') as fh:
        lineno = 0
        while True:
            raw = fh.readline()
            if not raw:
                break
            lineno += 1
            if not raw.strip():
                continue
            try:
                value = loader(raw.decode('utf-8'))
            except Exception as exc:
                torn = not raw.endswith(b'\n') and not fh.peek(1)
                if torn:
                    break
                if strict:
                    raise ValueError(
                        f'{path}:{lineno}: malformed JSONL row: '
                        f'{type(exc).__name__}: {exc}') from exc
                continue
            if require_object and not isinstance(value, dict):
                if strict:
                    raise ValueError(
                        f'{path}:{lineno}: JSONL row is not an object')
                continue
            yield lineno, value


def is_error_payload(obj):
    """True when an HTTP-200 JSON body is actually an API failure.

    Polymarket/Open-Meteo occasionally return a syntactically valid object such
    as ``{"error": "No orderbook exists ..."}`` or
    ``{"error": true, "reason": "The service is overloaded"}`` with status 200.
    Treating those as successful cache entries poisons every later reader and
    can hide a failed fetch behind a cache hit.  ``error: null`` and explicit
    success values remain valid.
    """
    if not isinstance(obj, dict):
        return False
    err = obj.get('error')
    if err not in (None, False, '', 0):
        return True
    if obj.get('success') is False:
        return True
    status = obj.get('status')
    if isinstance(status, int) and status >= 400:
        return True
    if isinstance(status, str) and status.strip().lower() in (
            'error', 'failed', 'failure'):
        return True
    return False


def load_json(path):
    return _loads(open(path, encoding='utf-8').read())


def load_pyes_ledger(path, conds=None, start=None, end=None, strict=True):
    """Load the append-only weather ledger with last-write-wins semantics.

    Several quote desks used to call ``weather.annotate()`` in the same
    wall-clock second, so the ledger can contain multiple rows for one
    ``(condition, ts)``.  The last row written is the newest annotation; the
    previous replay loader sorted by ``(ts, p)`` and therefore selected the
    maximum p, which is an unintended YES-side bias.  Keep the last occurrence
    in file order and return the full row so scorecard callers retain p_grid,
    p_none and lead.
    """
    latest = {}
    if not os.path.exists(path):
        return []
    for lineno, row in iter_jsonl(path, strict=strict, require_object=True):
        if not isinstance(row, dict):
            if strict:
                raise ValueError(f'{path}:{lineno}: p_yes row is not an object')
            continue
        cond, ts, p = row.get('cond'), row.get('ts'), row.get('p')
        if cond is None or ts is None or p is None:
            if strict:
                raise ValueError(f'{path}:{lineno}: p_yes row missing cond/ts/p')
            continue
        if conds is not None and cond not in conds:
            continue
        try:
            ts = int(ts)
            p = float(p)
        except (TypeError, ValueError, OverflowError):
            if strict:
                raise ValueError(f'{path}:{lineno}: p_yes ts/p is not numeric')
            continue
        if not (math.isfinite(p) and 0.0 <= p <= 1.0):
            if strict:
                raise ValueError(f'{path}:{lineno}: p_yes p out of range')
            continue
        if start is not None and ts < int(start):
            continue
        if end is not None and ts > int(end):
            continue
        latest[(str(cond), ts)] = row
    return sorted(latest.values(), key=lambda r: (int(r['ts']), str(r['cond'])))


def _curl(url, out, post=None, timeout=30):
    # Let curl stream the response into the private attempt path instead of
    # holding a second copy in subprocess stdout.  The recorder requests many
    # book chunks in parallel; capturing every body in the parent process
    # raised the allocator high-water mark even though the parsed objects were
    # short-lived.  The file is still validated before fetch() publishes it.
    cmd = ['curl', '-s', '-f', '--compressed', '--max-time', str(timeout),
           '-x', PROXY, '-H', 'Accept: application/json',
           '-H', 'Accept-Encoding: gzip', '-o', out]
    if post is not None:
        cmd += ['-X', 'POST', '-H', 'Content-Type: application/json', '--data', post]
    cmd += [url]
    try:
        # curl's --max-time is not a process-level guarantee (DNS/proxy
        # pathology can leave the child wedged).  The OS timeout is the hard
        # bound that keeps a daemon cycle responsive and prevents hung fetch
        # workers from accumulating across retries.
        r = subprocess.run(cmd, capture_output=True,
                           timeout=float(timeout) + 5.0)
    except (OSError, subprocess.TimeoutExpired):
        try: os.remove(out)
        except OSError: pass
        return False
    if r.returncode != 0:
        try: os.remove(out)
        except OSError: pass
        return False
    # Keep compatibility with test doubles and the smart-search-style
    # fallbacks that expose the body on stdout instead of writing ``-o``.
    try:
        if not os.path.exists(out) or os.path.getsize(out) <= 0:
            body = getattr(r, 'stdout', b'') or b''
            if not body:
                return False
            with open(out, 'wb') as fh:
                fh.write(body)
        raw = open(out, 'rb').read()
        parsed = _loads(raw.decode('utf-8', 'replace'))
        if is_error_payload(parsed):
            raise ValueError('API error payload')
        return True
    except Exception:
        try: os.remove(out)
        except OSError: pass
        return False


def _via_smartsearch(url, out, timeout=30):
    # The proxy fetcher is OPTIONAL (this host may not have it installed at
    # all).  A missing binary must degrade to "fetch failed", never raise:
    # an uncaught FileNotFoundError here killed post_settle mid-watch and the
    # watchdog could only restart it into the same crash (FINDINGS 74).
    tmp = f'{out}.{os.getpid()}.{secrets.token_hex(4)}.tmp'
    try:
        r = subprocess.run(['smart-search', 'fetch', url, '--format', 'content',
                            '--output', tmp],
                           capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        try: os.remove(tmp)
        except OSError: pass
        return False
    if r.returncode != 0:
        try: os.remove(tmp)
        except OSError: pass
        return False
    try:
        raw = open(tmp, 'rb').read()
        parsed = _loads(raw.decode('utf-8', 'replace'))
        if is_error_payload(parsed):
            raise ValueError('API error payload')
        os.replace(tmp, out)
        return True
    except Exception:
        try: os.remove(tmp)
        except OSError: pass
        return False


def cache_path(url, post=None, cache_dir=None):
    """Return the deterministic raw-cache path for a fetch URL."""
    directory = CACHE if cache_dir is None else str(cache_dir)
    key = hashlib.sha1((url + (post or '')).encode()).hexdigest()[:16]
    return os.path.join(directory, key + '.json')


def fetch(url, out=None, post=None, tries=3, pause=1.0, force=False, timeout=30,
          ttl=None, breaker=True):
    """Return parsed JSON for `url`, cached. `post` = JSON body for POST.

    `ttl` (seconds): a cached copy younger than that is good enough even when
    `force=True`.  Some gamma pages are 5-6 MB; refetching them for every
    consumer (scorecard, edge_ledger, forecast_error, tests, the verdict
    chain) costs minutes on a slow link, while the content changes on the
    hour scale.  Freshness-sensitive callers simply leave `ttl` unset."""
    if out is None:
        out = cache_path(url, post=post)
    fresh = (ttl is not None and os.path.exists(out)
             and time.time() - os.path.getmtime(out) < ttl)
    cache_valid = False
    # A forced, non-TTL refresh is going to replace the cache.  Do not parse
    # the superseded file first: the recorder forces every book/trade request,
    # and parsing hundreds of old JSON responses before fetching their
    # replacements both burns CPU and leaves large temporary object graphs
    # resident long enough to inflate the long-running process RSS.
    if (os.path.exists(out) and os.path.getsize(out) > 2
            and (not force or fresh)):
        try:
            cached = _loads(open(out, encoding='utf-8').read())
            cache_valid = not is_error_payload(cached)
            if cache_valid:
                return cached
        except Exception:
            cache_valid = False
        if not cache_valid:
            # A corrupt/API-error cache entry must never be reused.
            try: os.remove(out)
            except OSError: pass
    # Circuit breaker: while the network/proxy is wedged, a fetch pass that
    # makes hundreds of calls would grind through 30s timeouts for hours and
    # freeze the whole daemon (observed 2026-10-15: a post-wake wedge stalled
    # cycles for 2681s/9418s, FINDINGS §76).  After a few consecutive failed
    # calls, short-circuit for a cool-down, then probe again -- callers already
    # treat None as "fetch failed" and retry, so this only changes timing.
    if breaker and time.time() < _BREAKER['until']:
        return None
    for i in range(tries):
        # Fetch into a private path and publish only after strict validation.
        # A forced refresh must not destroy the last known-good cache when the
        # network is temporarily down.
        attempt_out = f'{out}.{os.getpid()}.{secrets.token_hex(4)}.fetch.tmp'
        try:
            ok = (_curl(url, attempt_out, post=post, timeout=timeout) or
                  _via_smartsearch(url, attempt_out, timeout=timeout))
        except Exception:
            ok = False    # a broken fallback path must never kill a daemon
        if ok:
            try:
                parsed = _loads(open(attempt_out, encoding='utf-8').read())
                if not is_error_payload(parsed):
                    os.replace(attempt_out, out)
                    _BREAKER['fails'] = 0
                    _BREAKER['until'] = 0.0
                    return parsed
            except Exception:
                pass
        try: os.remove(attempt_out)
        except OSError: pass
        time.sleep(pause * (i + 1))
    if breaker:
        _BREAKER['fails'] += 1
        if _BREAKER['fails'] >= _BREAK_AFTER:
            _BREAKER['fails'] = 0
            _BREAKER['until'] = time.time() + _BREAK_SECONDS
            print(f"pmlib.fetch: {_BREAK_AFTER} consecutive failed fetches -> "
                  f"short-circuiting for {_BREAK_SECONDS}s (network/proxy down?)",
                  flush=True)
    return None


def breaker_cooldown():
    """Seconds until the fetch circuit breaker probes again (0 = closed).

    Read-only diagnostics: a caller that wants to RETRY a failed pass (rather
    than lose it) can wait exactly this long instead of guessing -- inside one
    process the breaker (FINDINGS §79) would otherwise fast-fail every retry
    for the whole cool-down."""
    return max(0.0, _BREAKER['until'] - time.time())


def utc_epoch(iso):
    """Parse an ISO timestamp as UTC without consulting the host timezone/DST.

    Accepts ``Z``, fractional seconds and explicit offsets.  Gamma/CLOB emit
    all three shapes; treating a valid offset or millisecond timestamp as
    invalid silently expired live markets.
    """
    if not isinstance(iso, str) or not iso.strip():
        return None
    value = iso.strip()
    if value.endswith(('Z', 'z')):
        value = value[:-1] + '+00:00'
    try:
        parsed = dt.datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


# ---------------------------------------------------------------- resolution cache
# A closed market's winner never changes, so cache it forever; an OPEN market is
# never cached (it may close later).  This makes post-settlement analysis
# (reconcile_settle.py / adjudicate.py) fast and idempotent.
_RESOLVED_CACHE = os.path.join(os.path.dirname(CACHE), 'settled_cache.json')
_COND_RE = re.compile(r'^0x[0-9a-fA-F]{64}$')


def _resolution_lock():
    """Exclusive cross-process lock for the read-modify-write cache update."""
    try:
        import fcntl
    except ImportError:          # pragma: no cover - Windows fallback
        return None
    parent = os.path.dirname(_RESOLVED_CACHE)
    if parent:
        os.makedirs(parent, exist_ok=True)
    fh = open(_RESOLVED_CACHE + '.lock', 'a+')
    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
    return fh


def _unlock_resolution(fh):
    if fh is None:
        return
    try:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except (ImportError, OSError):
        pass
    try:
        fh.close()
    except OSError:
        pass


def valid_condition_id(cond):
    """True for a real Polymarket condition id (0x + 32-byte hex)."""
    return isinstance(cond, str) and bool(_COND_RE.match(cond))


def definite_winner(win):
    """True only for a cache value with two bools and exactly one winner."""
    return (isinstance(win, dict)
            and isinstance(win.get('yes'), bool)
            and isinstance(win.get('no'), bool)
            and win['yes'] != win['no'])


def _load_resolved():
    try:
        raw = _loads(open(_RESOLVED_CACHE, encoding='utf-8').read())
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    # Never expose synthetic/test ids such as `0xwinner`, or malformed
    # non-boolean winners, to production paths.
    return {k: v for k, v in raw.items()
            if valid_condition_id(k) and definite_winner(v)}


def resolved_cache(with_provenance=False):
    """Snapshot of the permanent resolution cache (cond -> winner dict).

    Exposed as a seam so callers/tests can read the cache without triggering a
    fetch, and so a caller that discovered a resolution on its own (shadow's
    settle loop) can share it back via remember_resolution()."""
    rows = _load_resolved()
    if with_provenance:
        return rows
    return {cond: {'yes': row['yes'], 'no': row['no']}
            for cond, row in rows.items()}


def resolved_cache_with_provenance():
    """Snapshot including optional raw CLOB response evidence.

    This remains the legacy-compatible view: rows without a raw commitment are
    still returned so existing settlement plumbing can continue operating.
    Formal evidence checks must use :func:`strict_resolved_cache` or inspect
    :func:`resolution_provenance`; the winner-only shape alone is not proof of
    a verified CLOB settlement.
    """
    return _load_resolved()


def resolution_provenance(cond, row):
    """Classify one resolution row as verified, legacy, or invalid evidence.

    ``verified`` requires a definite winner, the matching condition id, an
    exactly-one-winner token payload, a matching canonical SHA-256 commitment,
    and the explicit CLOB provenance marker.  ``legacy`` is a definite winner
    without any raw-market commitment.  Anything that looks committed but does
    not verify is ``invalid`` and must never be treated as strict evidence.
    """
    if not valid_condition_id(cond) or not definite_winner(row):
        return {'status': 'invalid', 'reason': 'invalid condition or winner'}
    raw = row.get('raw_market')
    raw_sha = row.get('raw_market_sha256')
    provenance = row.get('provenance')
    if raw is None and raw_sha is None and provenance is None:
        return {'status': 'legacy', 'reason': 'winner-only cache row'}
    if not isinstance(raw, dict):
        return {'status': 'invalid', 'reason': 'raw_market is not an object'}
    if provenance != 'clob_market_response':
        return {'status': 'invalid', 'reason': 'missing CLOB provenance marker'}
    if (not isinstance(raw_sha, str) or len(raw_sha) != 64):
        return {'status': 'invalid', 'reason': 'invalid raw_market_sha256'}
    try:
        actual_sha = canonical_json_sha256(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        return {'status': 'invalid', 'reason': f'unhashable raw_market: {exc}'}
    if not secrets.compare_digest(actual_sha, raw_sha.lower()):
        return {'status': 'invalid', 'reason': 'raw_market_sha256 mismatch'}
    raw_cond = raw.get('condition_id', raw.get('conditionId'))
    if (not valid_condition_id(raw_cond)
            or raw_cond.lower() != cond.lower()):
        return {'status': 'invalid', 'reason': 'raw condition id mismatch'}
    tokens = raw.get('tokens')
    if not isinstance(tokens, list):
        return {'status': 'invalid', 'reason': 'raw tokens missing'}
    token_winners = {}
    for token in tokens:
        if not isinstance(token, dict) or 'winner' not in token:
            continue
        outcome = str(token.get('outcome', '')).strip().lower()
        if outcome in ('yes', 'no'):
            token_winners[outcome] = bool(token['winner'])
    expected = {'yes': row['yes'], 'no': row['no']}
    if token_winners != expected or not definite_winner(token_winners):
        return {'status': 'invalid', 'reason': 'raw token winners mismatch'}
    return {'status': 'verified', 'reason': None}


def resolution_provenance_summary(cache=None):
    """Count verified, legacy, and invalid entries in a resolution cache."""
    rows = _load_resolved() if cache is None else cache
    counts = {'verified': 0, 'legacy': 0, 'invalid': 0}
    reasons = {}
    for cond, row in (rows or {}).items():
        result = resolution_provenance(cond, row)
        counts[result['status']] += 1
        if result['reason']:
            reasons[result['reason']] = reasons.get(result['reason'], 0) + 1
    total = sum(counts.values())
    return {
        **counts,
        'total': total,
        'verified_fraction': counts['verified'] / total if total else 0.0,
        'reasons': dict(sorted(reasons.items())),
    }


def strict_resolved_cache():
    """Return only resolutions backed by a valid raw CLOB commitment."""
    return {
        cond: row for cond, row in _load_resolved().items()
        if resolution_provenance(cond, row)['status'] == 'verified'
    }


def cached_winner(cond, mem=None):
    """Winner dict from the PERMANENT cache only; never fetches.

    Returns None for anything not cached -- including closed-but-unresolved
    markets, which are deliberately never cached.  `mem` is an optional
    per-run dict so a pass over many conditions reads the file once.
    """
    if mem is not None and cond in mem:
        return mem[cond]
    w = resolved_cache().get(cond)
    if mem is not None:
        mem[cond] = w
    return w


def remember_resolution(cond, win, raw_market=None):
    """Persist a definite winner discovered outside resolved_winner().

    shadow.settle() fetches CLOB directly (short timeout, own budget); without
    this, every other consumer re-fetched the same market because the shared
    cache never learned the answer (2026-10-19: desk settled 52/159 of the
    10-18 cohort while the cache held 151/186)."""
    if not isinstance(win, dict):
        return
    if not valid_condition_id(cond):
        return
    if not definite_winner(win):
        return          # closed-but-unresolved / split payout: never cache
    if raw_market is None and isinstance(win.get('raw_market'), dict):
        raw_market = win.get('raw_market')
    entry = {'yes': win['yes'], 'no': win['no']}
    if raw_market is not None:
        if not isinstance(raw_market, dict):
            return
        try:
            raw_sha = canonical_json_sha256(raw_market)
        except (TypeError, ValueError, OverflowError):
            return
        entry.update(
            raw_market=raw_market,
            raw_market_sha256=raw_sha,
            provenance='clob_market_response',
        )
    lock = _resolution_lock()
    try:
        # Re-read under the lock: another desk may have written a different
        # resolution between our first read and this update.  Never overwrite
        # an existing definite winner.
        cache = _load_resolved()
        existing = cache.get(cond)
        if existing is not None:
            # Never overwrite a definite winner.  A legacy winner-only row may
            # be upgraded in place once the same winner is backed by a raw
            # CLOB response; this preserves old caches without claiming proof
            # for rows that have not been upgraded.
            if (not isinstance(existing, dict)
                    or existing.get('yes') != entry['yes']
                    or existing.get('no') != entry['no']
                    or existing.get('raw_market') is not None
                    or raw_market is None):
                return
        cache[cond] = entry
        try:
            atomic_write_json(_RESOLVED_CACHE, cache)
        except OSError:
            pass
    finally:
        _unlock_resolution(lock)


def resolved_winner(cond, mem=None):
    """Winner dict {'yes':bool,'no':bool} for a CLOSED market, else None.

    `mem` is an optional per-run dict (avoids re-reading the file / re-fetching
    open markets within one run).
    """
    if mem is not None and cond in mem:
        return mem[cond]
    cache = resolved_cache_with_provenance()
    if cond in cache:
        row = cache[cond]
        w = {'yes': row['yes'], 'no': row['no']}
        if mem is not None:
            mem[cond] = w
        return w
    d = fetch(f"https://clob.polymarket.com/markets/{cond}", force=True)
    w = None
    if isinstance(d, dict) and d.get('closed'):
        win = {}
        for t in (d.get('tokens') or []):
            if 'winner' in t:
                win[str(t.get('outcome', '')).lower()] = bool(t['winner'])
        # exactly one side must win: closed-but-unresolved (and split payouts)
        # report winner=false on BOTH tokens, and that must never be cached as
        # a resolution (the cache is permanent).
        if definite_winner(win):
            w = win
            if valid_condition_id(cond):
                remember_resolution(cond, w, raw_market=d)
                # If another process won the race, use its persisted value.
                w = cached_winner(cond, mem) or w
    if mem is not None:
        mem[cond] = w
    return w


def market_due(end_iso, now=None, grace=3600):
    """True if a market with this endDate could ALREADY be resolved.

    A market cannot resolve before its endDate, so callers can skip the CLOB
    fetch (and its latency/rate-limit cost) for markets still in the future.
    Unknown/unparseable end dates return True (fail open: always check).
    """
    if not end_iso:
        return True
    end_ts = utc_epoch(end_iso)
    if end_ts is None:
        return True
    return (now or time.time()) > end_ts + grace


def atomic_write_json(path, obj):
    """Write JSON to `path` atomically (tmp + os.replace).

    A reader that opens `path` mid-write sees either the old or the new file,
    never a truncated one -- important because the recorder/sweeper rewrite
    universe.json while the shadow desk reads it every cycle.

    The temp name is unique per writer: recorder and sweeper both rewrite
    universe.json (and two shadow desks both rewrite probs_*.json), so a shared
    `path + '.tmp'` would let one writer rename a file another is still filling.
    """
    tmp = "%s.%d.%s.tmp" % (path, os.getpid(), secrets.token_hex(4))
    try:
        with open(tmp, 'w', encoding='utf-8') as fh:
            # Python otherwise emits the non-standard NaN/Infinity tokens.
            # Strict readers reject those, so never publish such a file.
            json.dump(obj, fh, allow_nan=False)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
