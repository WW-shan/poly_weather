# Conversion Feasibility: 41-Event Pilot

**Date:** 2026-11-01
**Scope:** local/offline inspection only. No RPC, Gamma, or other network calls were made. No production code, strategy code, state, or existing evidence was modified.
**Verdict:** **The 41 pilot events cannot be fully decoded from local data without network access.** Of 208 deduplicated pilot conversion transactions, 8 have cached decoded records and 200 have only activity-row transaction hashes. None of the 38 pilot events with conversion activity has complete conversion coverage.

## Method

- Pilot universe: the 41 event slugs in `data/research/target_logic_2026-11-01/backtest/result.json`.
- Full conversion population: every `CONVERSION` row in the 79 `data/activity_windows/*.jsonl` files.
- Row de-duplication key: `(transactionHash, timestamp, type, conditionId, asset, size, usdcSize, eventSlug)`.
- Cached decode coverage: lowercased transaction-hash match against `data/target_conversions.json`.
- No index sets were inferred from prices, `usdcSize`, event titles, or trade activity.

## Full conversion population

The previously cited **19,885 rows / 3,249 events** are raw activity-window rows, not unique transactions.

| Measure | Count |
|---|---:|
| Raw conversion rows | 19,885 |
| Duplicate rows across overlapping windows | 411 |
| Deduplicated conversion rows | 19,474 |
| Unique conversion transaction hashes | 19,474 |
| Unique conversion event slugs | 3,249 |
| Cached decoded rows | 373 |
| Cached decoded unique transaction hashes | 373 |
| Cached decoded event slugs | 90 |
| Raw rows still undecoded | 19,512 |
| Unique transactions still undecoded | 19,101 |
| Event slugs still undecoded | 3,159 |

All 373 cached decoded transactions matched a transaction hash in `activity_windows`. The decoded cache spans `2026-10-12T16:36:47Z` through `2026-10-13T11:31:20Z`; it therefore does not cover the later pilot dates.

## Pilot coverage

The 41 pilot events comprise 5 events dated October 15, 19 dated October 23, and 17 dated October 24.

| Measure | Count |
|---|---:|
| Pilot events | 41 |
| Raw pilot conversion rows | 265 |
| Duplicate pilot rows | 57 |
| Deduplicated pilot conversion rows | 208 |
| Unique pilot conversion transaction hashes | 208 |
| Pilot events with at least one conversion | 38 |
| Pilot events with no conversion rows | 3 |
| Cached decoded pilot rows / transactions | 8 / 8 |
| Undecoded pilot transactions | 200 |
| Pilot events with complete conversion coverage | 0 of 38 |
| Pilot events with partial coverage | 5 |
| Pilot events with conversion but zero decoded rows | 33 |

The three pilot events with no conversion rows are the October 24 NYC, Tokyo, and Toronto events.

### Coverage by event date

| Event date | Events | Conversion tx | Cached decoded tx | Undecoded tx |
|---|---:|---:|---:|---:|
| 2026-10-15 | 5 | 47 | 8 | 39 |
| 2026-10-23 | 19 | 96 | 0 | 96 |
| 2026-10-24 | 17 | 65 | 0 | 65 |
| **Total** | **41** | **208** | **8** | **200** |

### The five partially covered events

| Event | Conversion tx | Cached decoded tx |
|---|---:|---:|
| highest-temperature-in-beijing-on-october-15-2026 | 13 | 3 |
| highest-temperature-in-helsinki-on-october-15-2026 | 13 | 1 |
| highest-temperature-in-shenzhen-on-october-15-2026 | 11 | 1 |
| highest-temperature-in-singapore-on-october-15-2026 | 7 | 1 |
| highest-temperature-in-tokyo-on-october-15-2026 | 3 | 2 |
| **Total** | **47** | **8** |

No October 23 or October 24 pilot conversion has a cached decode.

## Local-source audit

### `scripts/target_conversions.py`

- Reads activity through `load_all()`.
- Fetches event metadata from Gamma and caches only that metadata under `data/target_events/`.
- Fetches transaction inputs with `eth_getTransactionByHash` through a network RPC.
- Keeps fetched transaction inputs in memory only; it does not persist raw input, transaction objects, or receipts.
- Optionally writes decoded records with `indexSet`; `data/target_conversions.json` is that decoded output, not raw transaction evidence.
- Does not fetch `eth_getTransactionReceipt`.

A critical input-source gap is that `load_all()` scans only `data/activity_*.json`, `data/win_*.json`, `data/tr_*.json`, and `data/trades_probe.json`. It does not scan `data/activity_windows/*.jsonl`. Running the script unchanged therefore sees 373 total conversions and only 8 pilot conversions, not the 208 pilot conversions found in the activity windows.

### `data/target_events/`

- 186 event metadata files exist.
- All 41 pilot events have a metadata file.
- Every pilot metadata file has 11 markets with non-empty titles and condition IDs.
- Only 5 of 41 pilot metadata files have `negRiskMarketID` and explicit market indices; the other 36 lack both and rely on market-list order for bit-to-label mapping.
- The directory contains event metadata only: no transaction input, receipt, logs, or index set.

### `data/activity_windows/*.jsonl`

- 79 files; 61 contain at least one conversion row.
- Conversion rows contain activity fields such as `eventSlug`, pseudo `conditionId`, `size`, `usdcSize`, and `transactionHash`.
- They do not contain transaction `input`, `indexSet`, selected bucket indices, receipts, or logs.
- The pilot rows contain 5,211 deduplicated activity records: 3,955 trades, 961 merges, 208 conversions, and 87 redeems.

### `data/target_conversions.json`

- Contains 373 decoded records with `indexSet`, bits, labels, amount, and transaction hash.
- It does not contain the raw transaction input or a receipt needed to independently re-decode or verify those records.
- It supplies only the 8 pilot decodes described above.

### Other local sources checked

- `data/activity_*.json`, `win_*.json`, `tr_*.json`, `tk.json`, `activity_samples/*.jsonl`, and `target_open/closed.jsonl` contain activity or position records, not calldata.
- `data/tape/asset_index.sqlite` has only `tokens(token, cond, leg)`.
- `data/research/_quarantine_2026-10-27/pyes_ledger_pre_dedupe_20261027/pyes_ledger.jsonl.gz` contains price points (`ts`, `cond`, `p`), not transactions.
- `P0_CAPTURE_RECEIPTS_*.log` files are snapshot-job logs, not blockchain receipts.
- A repository-wide search under `data/` found no JSON/JSONL transaction-input or receipt cache (`input`, `rawTransaction`, `calldata`, `to`, `gasUsed`, `logsBloom`, or `transactionIndex` fields).
- `"indexSet"` appears in local JSON/JSONL only in `data/target_conversions.json`.

## Blockers

1. **Missing calldata:** 200 of 208 pilot conversion transactions have no locally cached transaction input.
2. **Wrong default input population:** the current decode script reads `load_all()`, which omits the 200 pilot transactions present only in `activity_windows`.
3. **No independent verification:** even the 8 cached decodes cannot be re-decoded offline because their raw inputs and receipts are absent.
4. **Partial metadata:** 36 of 41 pilot metadata files lack explicit indices and `negRiskMarketID`; bit labels for those events depend on list order.
5. **No safe inference path:** an activity row gives the event and amount, but not which NO buckets were burned or which YES buckets were minted. Inferring that vector from `usdcSize` or observed trades would fabricate coverage.

## Minimum safe next step

1. Build a frozen manifest of all 208 pilot conversion hashes from `activity_windows`, preserving the 8 already-decoded hashes as an audit subset.
2. In a separately approved, read-only network capture task, fetch and persist the complete transaction objects for the 200 missing hashes, preferably all 208 for uniform provenance. Store at minimum `hash`, `blockNumber`, `from`, `to`, and `input`, plus RPC source, capture timestamp, and SHA-256. Fetch receipts only if confirmation/status evidence is also required.
3. Run the decoder offline against that persisted cache. Require selector `0xc64748c4`, a market ID consistent with the event, valid bit indices, one decoded record per activity transaction, and an explicit unmatched/missing list.
4. Do not claim conversion coverage or construct a conversion-aware ledger until this capture and one-to-one reconciliation succeed.

## Non-claims

- The 8 cached pilot records are not independently verified here.
- The 200 missing transactions are not decoded.
- No conversion index sets were inferred or fabricated.
- The existing 373-row cache is useful evidence, but it is not a substitute for raw transaction inputs.

## Code follow-up: input-source gap fixed offline

The original `scripts/target_conversions.py` used `load_all()`, which omits
`data/activity_windows/*.jsonl`. This was fixed on 2026-11-01:

- `load_conversion_rows(paths)` now merges activity JSON and activity-window
  JSONL, filters `CONVERSION`, and de-duplicates overlapping windows.
- `scripts/test_target_conversions.py` covers merge and de-duplication.
- An offline dry run over the current files sees **19,474** unique conversion
  rows / transaction hashes across **3,249** events, matching the audit above.
- A `--limit N` smoke-test option was added for future network captures.

This fixes the local input-selection bug only. The decoder still cannot obtain
the missing transaction inputs without network/RPC access. No index sets were
inferred or fabricated, and the 8 cached decodes remain independently
unverified.
