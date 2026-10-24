#!/usr/bin/env python3
"""Fetch the reference address's COMPLETE closed-position history.

The data-api /closed-positions endpoint returns max 50 rows/page and can
return a transient empty page or a rate-limit error.  A single empty page is
not a reliable end marker: it previously truncated the scan by 476 rows.  We
scan a fixed range, retry empty/failed offsets, reject interior holes, and
union by `asset` with the existing file so positions that the API drops after
redemption are not lost from lifetime history.

Usage: python3 scripts/fetch_target_full.py [--out data/target_closed.jsonl]
"""
import json, os, subprocess, sys, time, argparse
from concurrent.futures import ThreadPoolExecutor, as_completed

ADDR = '0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D'
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
BASE = 'https://data-api.polymarket.com'
LIMIT = 50


def curl_json(url, timeout=45, retries=4):
    for i in range(retries):
        r = subprocess.run(['curl', '-sL', '--max-time', str(timeout), '--proxy', PROXY, url],
                           capture_output=True, text=True)
        try:
            return json.loads(r.stdout)
        except Exception:
            time.sleep(1.0 + i)
    return None


def closed_page(off):
    url = (f'{BASE}/closed-positions?user={ADDR}&limit={LIMIT}&offset={off}'
           f'&sortBy=TIMESTAMP&sortDirection=DESC')
    return curl_json(url)


def merge_rows(existing, fetched):
    """Union closed positions by asset, preferring the fresh row.

    The data API can stop returning previously closed positions after they are
    redeemed.  Overwriting the local history would therefore make the lifetime
    P&L shrink.  Keep the old rows and layer fresh observations on top.
    """
    merged = {r['asset']: r for r in existing if r.get('asset')}
    new_assets = 0
    for r in fetched:
        asset = r.get('asset')
        if not asset:
            continue
        if asset not in merged:
            new_assets += 1
        merged[asset] = r
    return merged, new_assets


def page_holes(pages):
    """Offsets before the last non-empty page that still returned no rows."""
    nonempty = [off for off, rows in pages.items() if rows]
    if not nonempty:
        return [], None
    last = max(nonempty)
    return sorted(off for off, rows in pages.items() if off < last and not rows), last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='data/target_closed.jsonl')
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--max-offset', type=int, default=62000,
                    help='scan offsets [0, max_offset); default covers the current '
                         '~58.5k rows with room for the redemptions the API drops')
    a = ap.parse_args()

    offsets = list(range(0, a.max_offset, LIMIT))
    pages, failed = {}, []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(closed_page, off): off for off in offsets}
        done = 0
        for fut in as_completed(futs):
            off = futs[fut]; done += 1
            d = fut.result()
            if not isinstance(d, list):
                failed.append(off); pages[off] = []; continue
            pages[off] = [r for r in d if isinstance(r, dict) and r.get('asset')]
            if done % 100 == 0:
                print(f'  {done}/{len(offsets)} pages, {sum(len(x) for x in pages.values())} rows, '
                      f'{time.time()-t0:.0f}s', flush=True)

    # Empty pages inside the data range are the dangerous failure mode: a rate
    # limit can return [] instead of an error.  Retry every empty/failed page,
    # harder when it lies before a known non-empty page.
    first_holes, last = page_holes(pages)
    retry = sorted(set(failed) | set(first_holes) |
                   {off for off, rows in pages.items() if not rows and off > (last or -1)})
    print(f'retrying {len(retry)} empty/failed pages', flush=True)
    for off in retry:
        before_last = last is not None and off < last
        attempts = 5 if before_last else 2
        for attempt in range(attempts):
            d = closed_page(off)
            if isinstance(d, list) and d:
                pages[off] = [r for r in d if isinstance(r, dict) and r.get('asset')]
                break
            time.sleep(0.4 * (attempt + 1))

    holes, last = page_holes(pages)
    if last is not None and last >= a.max_offset - 2 * LIMIT:
        print(f'WARNING: last data page {last} is close to max_offset {a.max_offset}; '
              f'rerun with a larger --max-offset')

    existing = []
    if os.path.exists(a.out):
        try:
            existing = [json.loads(line) for line in open(a.out) if line.strip()]
        except Exception as e:
            print(f'could not read existing history {a.out}: {e}')
            raise SystemExit(2)
    fetched = [r for rows in pages.values() for r in rows]
    merged, new_assets = merge_rows(existing, fetched)
    out_rows = [merged[a] for a in sorted(merged)]

    if holes:
        partial = a.out + '.partial'
        with open(partial, 'w') as f:
            for r in out_rows:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
        print(f'INCOMPLETE: {len(holes)} holes before last page {last}: {holes[:20]}')
        print(f'kept existing {a.out} unchanged; partial union written to {partial}')
        raise SystemExit(2)

    tmp = a.out + '.tmp'
    with open(tmp, 'w') as f:
        for r in out_rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    os.replace(tmp, a.out)
    print(f'wrote {len(out_rows)} unique closed positions -> {a.out}  '
          f'({time.time()-t0:.0f}s, fetched={len(fetched)}, existing={len(existing)}, '
          f'new_assets={new_assets}, retried={len(retry)}, last_page={last})')


if __name__ == '__main__':
    main()
