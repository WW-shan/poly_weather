# P0 target-ledger capture status

Updated: `2026-10-31T08:20Z`

- **Tool status: NARROW CAPTURE-COMPLETE** after independent review.
- **Full P0 ledger: PARTIAL / OPEN**.
- **Canonical schema-v5 three-source snapshot: NONE**.
- **Production decision: NO-GO**.

The current schema-v5 fetchers and auditor are fail-closed for their narrow
claim: if all three receipts validate, each source's pagination is proven
complete for that source. This does **not** prove an exchange-atomic
same-time account snapshot or a reconciled wallet ledger.

## What passed review

- Closed history follows every short-page continuation offset, proves fixed
  boundaries, and requires multi-confirmation empty terminal evidence.
- Activity pagination keeps all rows tied at the floor timestamp and requires
  a confirmed below-floor or empty terminal boundary.
- Open pagination never treats two capped sort directions as an exact-total
  proof. A cap-hit view remains incomplete without an independent terminal
  path that covers the capped set.
- Receipts bind page offsets/sizes/hashes, row and asset membership, terminal
  evidence, cap arithmetic, and manifest hashes. Impossible counts, holes,
  fabricated unions, and forged complete cap receipts are rejected.
- Focused P0 tests: **219 passed**. `compileall` and `git diff --check` pass.

## Real upstream attempts on 2026-10-31

The SOCKS5 proxy at `127.0.0.1:10808` returned HTTP 200 on a read-only API
probe, so the prior network block was gone. A real three-source atomic capture
was attempted with:

```bash
python3 scripts/target_snapshot.py \
  --out-root data/target_snapshots --timeout 1800
```

It did not publish a snapshot:

- **closed:** fetched `70,618`, unique `70,595`, `complete=False`; duplicate
  assets appeared across a changing live pagination and no terminal
  completeness proof was obtained.
- **open:** the child exceeded `1800s`; a separate open-only retry observed
  `CURRENT unique=11,664, proof=False` before being stopped. The account now
  exceeds the API's 10,000-row capped scan, so a capped pair cannot prove the
  full universe.
- **activity / 24h:** the API returned
  `max historical activity offset of 5000 exceeded` at offset 5500.
- **activity / 8h validation:** completed with `2,482` rows,
  `next_offset_proof=below_floor`, `cap_hit=False`, `complete=True`. This
  validates the v5 activity path but is not a three-source snapshot.

The atomic publisher removed the incomplete staging directory. No partial
bundle was promoted and no data was fabricated. Full attempt details:

`P0_CAPTURE_ATTEMPT_20261031.log`

The older `data/target_snapshots/20261030T132236Z` bundle is legacy-schema and
the auditor correctly refuses it. Its reviewed manifest is preserved as
`P0_LEGACY_SNAPSHOT_MANIFEST.json`; the 78 MB raw bundle remains local-only
under the ignored `data/target_snapshots/` directory and is not treated as a
canonical v5 capture.

## Why full P0 remains open

1. The three endpoints are concurrent but not exchange-atomic and have no
   common cutoff.
2. A complete open view above the 10,000-row cap needs an independent exact
   total or a different source; two capped directions are insufficient.
3. Cash reconciliation still requires opening and ending balances, deposits
   and withdrawals, a second bracketed snapshot, and an explained residual.
4. The current paper/live account records are research state, not
   exchange-signed account attestations.

Retry only after a complete v5 bundle can be obtained. A network/API failure
or cap hit remains a valid fail-closed outcome and must never be converted to
zero P&L or a partial PASS.
