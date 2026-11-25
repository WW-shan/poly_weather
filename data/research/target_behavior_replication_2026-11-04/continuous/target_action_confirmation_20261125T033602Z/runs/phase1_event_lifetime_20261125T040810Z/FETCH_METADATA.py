#!/usr/bin/env python3
import datetime as dt
import hashlib
import json
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path('/Users/ww/Project/poly_weather')
sys.path.insert(0, str(ROOT / 'scripts'))
import target_event_lifetime as tel

RUN = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase1_event_lifetime_20261125T040810Z'
EVENT_LIST = ROOT / 'data/research/target_behavior_replication_2026-11-04/continuous/target_action_confirmation_20261125T033602Z/runs/phase0_overlap_20261125T033602Z/PHASE1_EVENTS.tsv'
PROXY = 'socks5h://127.0.0.1:10808'


def utc_now():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def fetch(slug):
    url = 'https://gamma-api.polymarket.com/events?slug=' + slug
    last = None
    for attempt in range(4):
        proc = subprocess.run(
            ['curl', '-sS', '--max-time', '45', '--proxy', PROXY,
             '--write-out', '\n%{http_code}', url],
            capture_output=True, text=True)
        body, sep, status = proc.stdout.rpartition('\n')
        if proc.returncode == 0 and sep and status.strip() == '200':
            try:
                payload = json.loads(body)
            except json.JSONDecodeError as exc:
                last = f'invalid JSON: {exc}'
            else:
                if isinstance(payload, list) and len(payload) == 1:
                    return payload[0]
                last = f'expected exactly one event, got {type(payload).__name__}'
        else:
            last = proc.stderr.strip() or f'curl rc={proc.returncode} http={status.strip()}'
        time.sleep(min(8, 2 ** attempt))
    raise RuntimeError(f'{slug}: {last}')


slugs = [line.split('\t', 1)[0] for line in EVENT_LIST.read_text().splitlines() if line.strip()]
if len(slugs) != 47 or len(set(slugs)) != 47:
    raise SystemExit(f'expected 47 unique slugs, got {len(slugs)}/{len(set(slugs))}')
raw_rows = []
metadata = {}
for index, slug in enumerate(slugs, 1):
    event = fetch(slug)
    raw_rows.append({'slug': slug, 'fetched_utc': utc_now(), 'event': event})
    normalized = tel.normalize_gamma_event(event)
    if normalized['slug'] != slug:
        raise SystemExit(f'slug mismatch: {slug} != {normalized["slug"]}')
    metadata[slug] = normalized
    print(f'[{index:02d}/47] {slug} markets={len(normalized["markets"])} created={normalized["created_ts"]}', flush=True)

if set(metadata) != set(slugs):
    raise SystemExit('metadata population mismatch')
if any(not row['negRiskMarketID'] or not row['markets'] or row['created_ts'] is None for row in metadata.values()):
    raise SystemExit('incomplete normalized metadata')
indices = {}
for slug, row in metadata.items():
    event_indices = [market['idx'] for market in row['markets']]
    if len(event_indices) != len(set(event_indices)):
        raise SystemExit(f'duplicate market index for {slug}')
    if any(not market['conditionId'] for market in row['markets']):
        raise SystemExit(f'missing conditionId for {slug}')
    indices[slug] = len(event_indices)

raw_path = RUN / 'EVENT_METADATA_RAW.jsonl'
raw_path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in raw_rows))
metadata_path = RUN / 'EVENT_METADATA.json'
metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + '\n')
earliest = min(row['created_ts'] for row in metadata.values())
latest = max(row['created_ts'] for row in metadata.values())
manifest = {
    'schema': 'poly_weather.target_event_metadata_manifest.v1',
    'events': len(metadata),
    'source': 'https://gamma-api.polymarket.com/events?slug=<slug>',
    'fetched_utc': utc_now(),
    'earliest_created_ts': earliest,
    'earliest_created_utc': dt.datetime.fromtimestamp(earliest, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    'latest_created_ts': latest,
    'latest_created_utc': dt.datetime.fromtimestamp(latest, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    'raw_sha256': sha(raw_path),
    'normalized_sha256': sha(metadata_path),
    'market_counts': indices,
    'neg_risk_market_ids': sorted({row['negRiskMarketID'] for row in metadata.values()}),
}
(RUN / 'METADATA_MANIFEST.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
print(json.dumps(manifest, indent=2, sort_keys=True))
