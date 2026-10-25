#!/usr/bin/env python3
"""Build clean-NO sleeve weights from combined replay files.

The weight file is used by ``base5_sleeve_risk.py``.  A NO fill is included
only when the same replay file has no YES fill for that condition.  The
price band and time-to-end must both match the target sleeve; this matters
for fills at 0.85, which otherwise get misclassified from the 24-48h low
sleeve into the 3-12h q sleeve.

This is a research/accounting helper, not a trading signal and not a
real-money authorization.
"""
import argparse
import collections
import datetime as dt
import glob
import json
import os
import sys


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import pair_shadow_replay as psr


BANDS = (
    ('low_0.80-0.85_24-48h', 0.80, 0.85, 24.0, 48.0),
    ('q_0.85-0.88_3-12h', 0.85, 0.88, 3.0, 12.0),
    ('q_0.88-0.90_3-12h', 0.88, 0.90, 3.0, 12.0),
    ('q_0.90-0.92_3-12h', 0.90, 0.92, 3.0, 12.0),
    ('q_0.92-0.95_3-12h', 0.92, 0.95, 3.0, 12.0),
)
DEFAULT_NORMALIZED_TOTAL = 17853.235378


def sleeve_for(price, lead):
    for name, lo, hi, hlo, hhi in BANDS:
        if lo <= price < hi and hlo < lead <= hhi:
            return name
    return None


def load_ends():
    _tok, _vol, _tick, ends, _keep = psr.load_meta('highest')
    return ends


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', required=True,
                    help='replay JSON glob; repeat for multiple sets')
    ap.add_argument('--out', required=True)
    ap.add_argument('--normalize-total', type=float,
                    default=DEFAULT_NORMALIZED_TOTAL)
    ap.add_argument('--yes-exclusion', choices=('perfile', 'global'),
                    default='perfile')
    a = ap.parse_args(argv)

    paths = sorted({p for pattern in a.glob for p in glob.glob(pattern)})
    if not paths:
        raise SystemExit('no replay files matched')
    ends = load_ends()

    payloads = []
    global_yes = set()
    for path in paths:
        payload = json.load(open(path))
        fills = payload.get('fills') or []
        yes = {f['cond'] for f in fills
               if f.get('leg') == 'yes'}
        if a.yes_exclusion == 'global':
            global_yes |= yes
        payloads.append((path, fills, yes))

    fills_by_band = collections.Counter()
    shares_by_band = collections.Counter()
    missing_end = 0
    unclassified = 0
    for path, fills, file_yes in payloads:
        excluded = global_yes if a.yes_exclusion == 'global' else file_yes
        for fill in fills:
            if fill.get('leg') != 'no' or fill.get('cond') in excluded:
                continue
            end = ends.get(fill['cond'])
            if end is None:
                missing_end += 1
                continue
            try:
                lead = (float(end) - float(fill['ts'])) / 3600.0
                price = float(fill['price'])
                size = float(fill['size'])
            except (KeyError, TypeError, ValueError):
                unclassified += 1
                continue
            name = sleeve_for(price, lead)
            if name is None or size <= 0:
                unclassified += 1
                continue
            fills_by_band[name] += 1
            shares_by_band[name] += size

    raw_total = sum(shares_by_band.values())
    if raw_total <= 0:
        raise SystemExit('no clean-NO fills in target sleeves')
    scale = a.normalize_total / raw_total
    weights = {name: shares_by_band[name] * scale for name, *_ in BANDS}
    out = dict(
        generated_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
        method='clean-NO fills; exclude same-replay YES conditions; exact '
               'target price band + time-to-end; normalize total shares',
        sources=paths,
        yes_exclusion=a.yes_exclusion,
        raw_clean_fills=sum(fills_by_band.values()),
        raw_clean_shares=raw_total,
        normalized_total=a.normalize_total,
        weights=weights,
        fill_counts={name: fills_by_band[name] for name, *_ in BANDS},
        shares={name: shares_by_band[name] for name, *_ in BANDS},
        missing_end_fills=missing_end,
        unclassified_fills=unclassified,
    )
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, 'w') as fh:
        json.dump(out, fh, indent=1)
        fh.write('\n')
    print(json.dumps({k: out[k] for k in
                      ('raw_clean_fills', 'raw_clean_shares', 'fill_counts',
                       'missing_end_fills', 'unclassified_fills')}, indent=1))
    print('wrote', a.out)


if __name__ == '__main__':
    main()
