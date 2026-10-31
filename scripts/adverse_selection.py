#!/usr/bin/env python3
"""Adverse selection: what does the mid do AFTER our quote gets filled?

For every in-window fill/complete purchase we look up the book mid for that side at the fill
instant and at +H minutes (H = 10, 60), then compute

    drift_H = mid(t0 + H) - fill_price

For a BUY (all our fills are buys) a NEGATIVE drift means the market repriced
through us -- we were picked off.  Aggregated by city this gives the mechanism
behind §89's persistent losers (atlanta/shenzhen/munich...) and a same-data
test of the nc-arm hypothesis, months before its 2-week P&L read.

Data: data/tape/books.jsonl (~2-min cadence per cond) + an arm's events.
Target snapshot = first one at/after t0+H within +H..H+600s; stale >600s -> drop.

Run: python3 scripts/adverse_selection.py --dir data/shadow \
       --since YYYY-MM-DDTHH:MM:SSZ --until YYYY-MM-DDTHH:MM:SSZ \
       --json markout.json [--top 12]
"""
import argparse
import bisect
import datetime as dt
import hashlib
import json
import math
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import book_tape
import pmlib

CITY_RE = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')
HORIZONS = (600, 3600)          # seconds: +10 min, +1 h
MARKOUT_SLACK = 600
PURCHASE_EVS = ('fill', 'complete', 'complete_naked')
SCHEMA_VERSION = 1


def _mean(values):
    values = list(values)
    if not values:
        raise ValueError('mean requires at least one value')
    return math.fsum(values) / len(values)


def _median(values):
    values = sorted(values)
    if not values:
        raise ValueError('median requires at least one value')
    middle = len(values) // 2
    if len(values) % 2:
        return values[middle]
    return (values[middle - 1] + values[middle]) / 2.0


def parse_epoch(value):
    """Parse a numeric epoch or the canonical UTC timestamp used by the gate."""
    if isinstance(value, bool):
        raise ValueError('timestamp must not be boolean')
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        try:
            out = dt.datetime.strptime(
                str(value), '%Y-%m-%dT%H:%M:%SZ').replace(
                    tzinfo=dt.timezone.utc).timestamp()
        except Exception as exc:
            raise ValueError(f'invalid UTC timestamp: {value!r}') from exc
    if not math.isfinite(out) or out <= 0:
        raise ValueError(f'invalid UTC timestamp: {value!r}')
    return out


def _event_key(event):
    if event.get('ev') not in PURCHASE_EVS:
        return json.dumps(event, sort_keys=True, separators=(',', ':'),
                          allow_nan=False)
    def normalized(value):
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return value
        return value

    identity = {
        'ev': event.get('ev'), 'print_ts': normalized(event.get('print_ts')),
        'cond': event.get('cond'), 'leg': event.get('leg'),
        'price': normalized(event.get('price')),
        'size': normalized(event.get('size')),
        'wallet': str(event.get('wallet') or '').lower(),
        'asset': event.get('asset'),
        'side': str(event.get('side') or '').lower(),
        'cause': event.get('cause'),
        't0': normalized(event.get('t0')),
    }
    if event.get('print_ts') is None:
        identity['ts'] = normalized(event.get('ts'))
    return json.dumps(identity, sort_keys=True, separators=(',', ':'),
                      allow_nan=False)


def load_purchase_events(state_dir, since=None, until=None, events_path=None):
    """Load unique fill/complete purchases selected by *booking* timestamp.

    Returns ``(purchases, provenance)``.  ``selected_purchases`` counts rows
    before exact-event deduplication; ``unique_purchases`` is the executed set
    used by markout aggregation.  The full event-file hash makes the selected
    window reproducible and lets the target gate bind the markout artifact to
    the ledger it evaluated.
    """
    since = None if since is None else parse_epoch(since)
    until = None if until is None else parse_epoch(until)
    if since is not None and until is not None and until < since:
        raise ValueError('until must be >= since')
    path = events_path or os.path.join(state_dir, 'events.jsonl')
    with open(path, 'rb') as fh:
        raw = fh.read()
    if raw and not raw.endswith(b'\n'):
        raise ValueError(f'{path}: event ledger is missing a final newline')
    source_sha = hashlib.sha256(raw).hexdigest()
    rows = []
    for lineno, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            raise ValueError(f'{path}:{lineno}: blank event ledger line')
        try:
            event = pmlib.loads_strict(line.decode('utf-8'))
        except Exception as exc:
            raise ValueError(f'{path}:{lineno}: malformed event JSON') from exc
        if not isinstance(event, dict):
            raise ValueError(f'{path}:{lineno}: event is not an object')
        if event.get('ev') not in PURCHASE_EVS:
            continue
        try:
            ts = parse_epoch(event.get('ts'))
            raw_price = event.get('price')
            raw_size = event.get('size')
            if isinstance(raw_price, bool) or isinstance(raw_size, bool):
                raise ValueError('boolean purchase field')
            price = float(raw_price)
            size = float(raw_size)
            if event.get('print_ts') is None:
                raise ValueError('purchase event missing print_ts')
            print_ts = parse_epoch(event.get('print_ts'))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{path}:{lineno}: malformed purchase event') from exc
        if (event.get('leg') not in ('yes', 'no')
                or not isinstance(event.get('cond'), str)
                or not event['cond']
                or not math.isfinite(price) or not 0.0 <= price <= 1.0
                or not math.isfinite(size) or size <= 0.0):
            raise ValueError(f'{path}:{lineno}: malformed purchase event')
        if print_ts > ts + 1e-6:
            raise ValueError(f'{path}:{lineno}: purchase print_ts is in the future')
        if since is not None and ts < since:
            continue
        if until is not None and ts > until:
            continue
        if since is not None and print_ts < since:
            raise ValueError(
                f'{path}:{lineno}: purchase print_ts precedes study since')
        rows.append(event)
    unique = []
    seen = set()
    for event in rows:
        key = _event_key(event)
        if key in seen:
            continue
        seen.add(key)
        unique.append(event)
    provenance = dict(
        source_events_sha256=source_sha,
        source_events_path=os.path.abspath(path),
        source_events_size=len(raw),
        selected_purchases=len(rows),
        unique_purchases=len(unique),
        since=since,
        until=until,
    )
    return unique, provenance


def load_mid_index(conds, books_path='data/tape/books.jsonl', empty_path=None,
                   until=None, max_horizon=None, slack=MARKOUT_SLACK):
    """(cond, leg) -> [(ts, mid-or-None)] sorted, including clears."""
    until = None if until is None else parse_epoch(until)
    max_horizon = max(HORIZONS) if max_horizon is None else float(max_horizon)
    slack = float(slack)
    if (not math.isfinite(max_horizon) or max_horizon <= 0
            or not math.isfinite(slack) or slack < 0):
        raise ValueError('max_horizon must be positive and slack non-negative')
    observation_cap = (until + max_horizon + slack
                       if until is not None else None)
    _require_complete_jsonl(books_path, 'book tape')
    if empty_path and os.path.abspath(empty_path) != os.path.abspath(books_path):
        _require_complete_jsonl(empty_path, 'empty-book sidecar')
    idx = {}
    for source_path, _, b in book_tape.iter_rows(
            books_path, empty_path=empty_path, strict=True):
        c = b.get('cond')
        if c not in conds:
            continue
        ts = b.get('ts')
        if isinstance(ts, bool):
            raise ValueError(f'book tape has boolean timestamp for {c}')
        try:
            ts = float(ts)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'book tape has invalid timestamp for {c}') from exc
        if not math.isfinite(ts) or ts <= 0:
            raise ValueError(f'book tape has invalid timestamp for {c}')
        if observation_cap is not None and ts > observation_cap:
            continue
        empty_marker = b.get('empty')
        in_empty_sidecar = (empty_path and os.path.abspath(source_path) ==
                            os.path.abspath(empty_path))
        if (('empty' in b and empty_marker is not True)
                or (in_empty_sidecar and empty_marker is not True)):
            raise ValueError(f'book tape has invalid empty marker for {c}')
        if empty_marker is True:
            for leg in ('yes', 'no'):
                idx.setdefault((c, leg), {})[ts] = None
            continue
        for leg in ('yes', 'no'):
            bid, ask = b.get(f'{leg}_bid'), b.get(f'{leg}_ask')
            if bid is None and ask is None:
                continue
            if bid is None or ask is None or isinstance(bid, bool) or isinstance(ask, bool):
                raise ValueError(f'book tape has incomplete {leg} quote for {c}')
            try:
                bid = float(bid)
                ask = float(ask)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f'book tape has invalid {leg} quote for {c}') from exc
            if (not all(math.isfinite(v) for v in (bid, ask))
                    or not 0.0 <= bid <= ask <= 1.0):
                raise ValueError(f'book tape has crossed or invalid {leg} quote for {c}')
            mid = (bid + ask) / 2
            idx.setdefault((c, leg), {})[ts] = mid
    for key, rows in list(idx.items()):
        idx[key] = sorted(rows.items())
    return idx


def _require_complete_jsonl(path, label):
    """Reject a valid-but-torn final row in formal markout inputs."""
    if not path or not os.path.exists(path) or os.path.getsize(path) == 0:
        return
    with open(path, 'rb') as fh:
        fh.seek(-1, os.SEEK_END)
        if fh.read(1) != b'\n':
            raise ValueError(f'{label} is missing a final newline')


def file_signature(path):
    """Cheap identity snapshot used to detect tape changes during analysis."""
    if not path or not os.path.exists(path):
        return None
    stat = os.stat(path)
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)


def file_manifest(path, *, label='book tape'):
    """Content manifest for one markout input file, including absence."""
    if not isinstance(path, str) or not path:
        raise ValueError(f'{label} path is missing')
    exists = os.path.isfile(path)
    digest = None
    if exists:
        h = hashlib.sha256()
        with open(path, 'rb') as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b''):
                h.update(chunk)
        digest = h.hexdigest()
    return dict(
        path=os.path.abspath(path),
        exists=exists,
        size=(os.path.getsize(path) if exists else None),
        sha256=digest,
    )


def _validate_file_manifest(manifest, label):
    if not isinstance(manifest, dict):
        raise ValueError(f'{label} manifest is missing')
    path = manifest.get('path')
    exists = manifest.get('exists')
    size = manifest.get('size')
    digest = manifest.get('sha256')
    if (not isinstance(path, str) or not path
            or not isinstance(exists, bool) or exists is not True
            or isinstance(size, bool) or not isinstance(size, int) or size < 0
            or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest)
            or not os.path.isfile(path)):
        raise ValueError(f'{label} manifest is invalid or file is missing')
    if os.path.getsize(path) != size:
        raise ValueError(f'{label} file size does not match manifest')
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            h.update(chunk)
    if h.hexdigest() != digest:
        raise ValueError(f'{label} file hash does not match manifest')
    return os.path.abspath(path)


def mid_before(idx, cond, leg, ts):
    rows = idx.get((cond, leg)) or []
    i = bisect.bisect_right([r[0] for r in rows], ts) - 1
    return rows[i] if i >= 0 and rows[i][1] is not None else None


def mid_at(idx, cond, leg, t0, horizon, slack=600):
    rows = idx.get((cond, leg)) or []
    target = t0 + horizon
    left = bisect.bisect_right([r[0] for r in rows], target) - 1
    if left >= 0 and rows[left][1] is None:
        return None
    i = bisect.bisect_left([r[0] for r in rows], target)
    if i >= len(rows):
        return None
    ts, mid = rows[i]
    if mid is None or ts > target + slack:
        return None
    return ts, mid


def fill_drifts(fills, idx, horizons=HORIZONS, city_map=None,
                since=None, until=None, slack=MARKOUT_SLACK):
    """[dict(cond, leg, price, size, city, drift_600, drift_3600)].

    Purchases whose quote-time mid is stale (>600s before the print) are
    dropped.  Event-carried slug metadata is authoritative; the universe map is
    only a legacy fallback for old rows.
    """
    out = []
    since = None if since is None else parse_epoch(since)
    until = None if until is None else parse_epoch(until)
    for f in fills:
        if f.get('ev', 'fill') not in PURCHASE_EVS:
            continue
        booking_ts = parse_epoch(f.get('ts'))
        if since is not None and booking_ts < since:
            continue
        if until is not None and booking_ts > until:
            continue
        t0 = f.get('print_ts')
        t0 = booking_ts if t0 is None else parse_epoch(t0)
        base = mid_before(idx, f['cond'], f['leg'], t0)
        if not base or t0 - base[0] > 600:
            continue
        m = CITY_RE.search(f.get('slug') or '')
        city = m.group(1) if m else None
        if city is None and city_map:
            city = city_map.get(f['cond'], (None, None))[0]
        rec = dict(cond=f['cond'], leg=f['leg'], price=float(f['price']),
                   size=float(f['size']), city=city, ev=f.get('ev', 'fill'),
                   booking_ts=booking_ts)
        for H in horizons:
            t = mid_at(idx, f['cond'], f['leg'], t0, H, slack=slack)
            rec[f'drift_{H}'] = (t[1] - rec['price']) if t else None
        out.append(rec)
    return out


def overall_summary(rows, horizons=HORIZONS):
    """Overall markout stats by horizon for the target-replication gate."""
    out = {}
    for horizon in horizons:
        vals = [float(r[f'drift_{horizon}']) for r in rows
                if r.get(f'drift_{horizon}') is not None]
        if not vals:
            out[str(horizon)] = dict(n=0, mean_drift=0.0,
                                     median_drift=0.0, pickoff_frac=0.0)
            continue
        out[str(horizon)] = dict(
            n=len(vals), mean_drift=_mean(vals),
            median_drift=_median(vals),
            pickoff_frac=sum(v < -0.01 for v in vals) / len(vals),
        )
    return out


def by_city(rows, horizon=3600):
    agg = {}
    for r in rows:
        d = r.get(f'drift_{horizon}')
        if d is None:
            continue
        a = agg.setdefault(r['city'] or '?', dict(n=0, drift=[], adv=0))
        a['n'] += 1
        a['drift'].append(d)
        a['adv'] += 1 if d < -0.01 else 0
    return {c: dict(n=a['n'], mean_drift=_mean(a['drift']),
                    median_drift=_median(a['drift']),
                    pickoff_frac=a['adv'] / a['n'])
            for c, a in agg.items()}


def build_markout_payload(purchases, idx, city_map=None, since=None, until=None,
                          provenance=None, horizons=HORIZONS,
                          slack=MARKOUT_SLACK, book_provenance=None):
    """Build a gate-verifiable markout artifact for one fixed window."""
    since = parse_epoch(since)
    until = parse_epoch(until)
    if until < since:
        raise ValueError('until must be >= since')
    if not isinstance(provenance, dict):
        raise ValueError('purchase provenance is required')
    unique_purchases = provenance.get('unique_purchases')
    selected_purchases = provenance.get('selected_purchases')
    if (not isinstance(unique_purchases, int) or isinstance(unique_purchases, bool)
            or unique_purchases < 0
            or not isinstance(selected_purchases, int)
            or isinstance(selected_purchases, bool)
            or selected_purchases < unique_purchases):
        raise ValueError('invalid purchase provenance counts')
    rows = fill_drifts(purchases, idx, horizons=horizons,
                       city_map=city_map, since=since, until=until,
                       slack=slack)
    overall = overall_summary(rows, horizons=horizons)
    for horizon, row in overall.items():
        if int(row['n']) > unique_purchases:
            raise ValueError(
                f'markout horizon {horizon} has more samples than purchases')
    observation_cap = until + max(horizons) + float(slack)
    observed = [ts for rows_by_ts in idx.values() for ts, _mid in rows_by_ts]
    max_observed_ts = max(observed, default=None)
    if max_observed_ts is not None and max_observed_ts > observation_cap:
        raise ValueError('book observations exceed the fixed-window cap')
    if any(int(row['n']) > 0 for row in overall.values()):
        if not isinstance(book_provenance, dict):
            raise ValueError('book provenance is required for markout samples')
        books_path = _validate_file_manifest(
            book_provenance.get('books'), 'book_tape')
        empty_books_path = _validate_file_manifest(
            book_provenance.get('empty_books'), 'empty_books')
        if book_provenance['books'].get('size', 0) <= 0:
            raise ValueError('book tape is empty despite markout samples')
        recorded_cap = book_provenance.get('observation_cap')
        recorded_max = book_provenance.get('max_observed_ts')
        if recorded_cap is not None:
            try:
                recorded_cap = float(recorded_cap)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError('book observation cap is invalid') from exc
            if (not math.isfinite(recorded_cap)
                    or recorded_cap < since
                    or recorded_cap > observation_cap):
                raise ValueError('book observation cap is outside the markout window')
        if recorded_max is not None:
            try:
                recorded_max = float(recorded_max)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError('book max observation is invalid') from exc
            if (not math.isfinite(recorded_max)
                    or recorded_max < since
                    or recorded_max > observation_cap
                    or max_observed_ts is None
                    or abs(recorded_max - max_observed_ts) > 1e-6):
                raise ValueError('book max observation does not match book tape')
    else:
        books_path = empty_books_path = None
    source = dict(
        sha256=provenance['source_events_sha256'],
        path=provenance['source_events_path'],
        size=provenance['source_events_size'],
        selected_purchases=selected_purchases,
        unique_purchases=unique_purchases,
    )
    prov = dict(
        generator='scripts/adverse_selection.py',
        since=since,
        until=until,
        horizons=[int(h) for h in horizons],
        slack_seconds=float(slack),
        observation_cap=observation_cap,
        max_observed_ts=max_observed_ts,
        source_events_sha256=provenance['source_events_sha256'],
        source_events_path=provenance['source_events_path'],
        source_events_size=provenance['source_events_size'],
        selected_purchases=selected_purchases,
        unique_purchases=unique_purchases,
        book_tape=(book_provenance.get('books')
                   if isinstance(book_provenance, dict) else None),
        empty_books=(book_provenance.get('empty_books')
                     if isinstance(book_provenance, dict) else None),
    )
    if books_path:
        prov['books_path'] = books_path
    if empty_books_path:
        prov['empty_books_path'] = empty_books_path
    return dict(
        schema_version=SCHEMA_VERSION,
        since=since,
        until=until,
        purchases=unique_purchases,
        overall=overall,
        by_city=by_city(rows, max(horizons)),
        source_events=source,
        provenance=prov,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default='data/shadow')
    ap.add_argument('--since', default=None,
                    help='inclusive purchase booking time (UTC ISO or epoch)')
    ap.add_argument('--until', default=None,
                    help='inclusive purchase booking time (UTC ISO or epoch)')
    ap.add_argument('--top', type=int, default=12)
    ap.add_argument('--json', default=None)
    ap.add_argument('--books', default='data/tape/books.jsonl')
    ap.add_argument('--empty-books', default=None)
    a = ap.parse_args()
    if a.json and (a.since is None or a.until is None):
        ap.error('--json requires --since and --until for reproducible provenance')
    try:
        since = None if a.since is None else parse_epoch(a.since)
        until = None if a.until is None else parse_epoch(a.until)
    except ValueError as exc:
        ap.error(str(exc))
    purchases, provenance = load_purchase_events(
        a.dir, since=since, until=until)
    from city_pnl import cond_city_map
    city_map = cond_city_map()
    empty_books = (book_tape.empty_path_for(a.books)
                   if a.empty_books is None else a.empty_books)
    before_books = file_signature(a.books)
    before_empty = file_signature(empty_books)
    idx = load_mid_index(
        {f['cond'] for f in purchases}, books_path=a.books,
        empty_path=empty_books, until=until)
    if (file_signature(a.books) != before_books
            or file_signature(empty_books) != before_empty):
        raise ValueError('book tape changed during markout analysis')
    rows = fill_drifts(purchases, idx, city_map=city_map,
                       since=since, until=until)
    print(f"purchases analysed: {len(rows)} of {len(purchases)} unique "
          f"({provenance['selected_purchases']} selected rows)")
    for H, label in ((600, '+10min'), (3600, '+1h')):
        vals = [r[f'drift_{H}'] for r in rows if r.get(f'drift_{H}') is not None]
        if not vals:
            continue
        adv = sum(1 for v in vals if v < -0.01) / len(vals)
        print(f"  all-market {label}: n={len(vals)}  mean drift {_mean(vals):+.4f}"
              f"  median {_median(vals):+.4f}  pickoff(<-1c) {adv:.1%}")
    agg = by_city(rows, 3600)
    ranked = sorted(agg.items(), key=lambda kv: kv[1]['mean_drift'])
    print(f"\n按城市 (+1h, 均值最差在前) top{min(a.top, len(ranked))}:")
    print(f"{'city':<16}{'n':>5}{'mean':>9}{'median':>9}{'pickoff':>9}")
    for c, s in ranked[:a.top]:
        print(f"{c:<16}{s['n']:>5}{s['mean_drift']:>+9.4f}{s['median_drift']:>+9.4f}"
              f"{s['pickoff_frac']:>9.1%}")
    print("\n最好 5 城:")
    for c, s in ranked[-5:]:
        print(f"{c:<16}{s['n']:>5}{s['mean_drift']:>+9.4f}{s['median_drift']:>+9.4f}"
              f"{s['pickoff_frac']:>9.1%}")
    if a.json:
        book_provenance = dict(
            books=file_manifest(a.books, label='book_tape'),
            empty_books=file_manifest(empty_books, label='empty_books'),
        )
        if (file_signature(a.books) != before_books
                or file_signature(empty_books) != before_empty):
            raise ValueError('book tape changed while hashing markout provenance')
        payload = build_markout_payload(
            purchases, idx, city_map=city_map, since=since, until=until,
            provenance=provenance, book_provenance=book_provenance)
        with open(a.json, 'w') as fh:
            json.dump(payload, fh, indent=1, sort_keys=True, allow_nan=False)
        print(f"\n-> {a.json}")


if __name__ == '__main__':
    main()
