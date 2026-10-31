# Target Logic Research Archive

**Snapshot boundary (UTC):** `2026-10-31T16:52:18Z`  
**Archive scope:** documentation-only, additive archive of the target-event-logic research trail.  
**Current production decision in the indexed material:** **NO-GO / research only**. No real money, no leverage, and no reduction of existing production gates.

## 1. Purpose

This archive preserves the evidence trail for the question:

> Given the target's current inventory, market state, event structure, and time to resolution, what action does it take, and what objective function explains that action?

It separates three objects that earlier research sometimes mixed:

1. **Outcome attribution** — which months, windows, price bands, conditions, or tails made money.
2. **Execution evidence** — whether a historical print was observable, queued, and fillable.
3. **Trading logic** — the state-dependent inventory path the target appears to follow.

This is an index and integrity record. It is not a new backtest, a promotion document, or a claim that any historical result is executable forward.

## 2. Scope

The manifest covers:

- every file under `data/research/**`, except the three archive files themselves;
- the top-level research documents:
  - `README.md`
  - `PLAN.md`
  - `FINDINGS.md`
  - `CONCLUSION.md`
  - `ANALYSIS.md`
  - `STRATEGY.md`
  - `TARGET_LONGTERM_ANALYSIS.md`
  - `TARGET_OPERATIONS.md`
  - `GATE_RUNBOOK.md`
  - `GO_LIVE.md`
- the 33 `scripts/target_*.py` scripts and the 14 key replay/gate scripts selected for this archive:
  - `aggregate_replay_evidence.py`
  - `audit_replay.py`
  - `basket_replay.py`
  - `carry_gate.py`
  - `combined_historical_replay.py`
  - `combined_sleeve_replay.py`
  - `forward3_gate.py`
  - `forward_gate.py`
  - `forward_h12_gate.py`
  - `gate_scorecard.py`
  - `gate_watch.py`
  - `pair_shadow_replay.py`
  - `queue_replay.py`
  - `repair_replay.py`

The manifest does **not** include `data/activity_windows/**`, `data/target_*.jsonl`, `data/tape/**`, production code outside the listed scripts, or operational logs outside `data/research/**`. Those inputs are referenced by reports but are outside the requested manifest boundary.

## 3. Archive policy

1. **No evidence was moved, deleted, rewritten, or truncated.** All indexed artifacts remain at their original paths.
2. **The archive is additive.** The only files created by this task are the three files in this directory.
3. **Quarantine and frozen trees are preserved.** They are labeled, not repaired in place.
4. **The manifest is a byte-level snapshot.** It records path, size, UTC mtime, SHA-256, category, evidence level, and status as observed at the snapshot boundary.
5. **Hashes are not truth claims.** A matching hash proves byte identity to the snapshot, not that the artifact is methodologically valid or profitable.
6. **Classification is navigational.** Category, evidence level, and status are assigned from path, filename, and the current synthesis/status documents. They do not replace reading the artifact.
7. **Later changes require a new snapshot.** Files added or modified after the boundary are not covered until the manifest is regenerated.
8. **No production state was changed.** No process was restarted, stopped, retuned, or promoted by this archive work.

## 4. Evidence levels

| Level | Definition | What it can support | What it cannot support |
|---|---|---|---|
| `E0-excluded` | Explicitly quarantined, pre-fix, non-causal, malformed, or otherwise excluded evidence. | Audit history and failure forensics. | Any current P&L, fill, gate, or strategy conclusion. |
| `E1-raw` | Raw observations: tapes, snapshots, logs, capture attempts, manifests, activity inputs. | Existence, provenance, and descriptive counts. | Fillability, strategy edge, or a reconciled cash result by itself. |
| `E2-historical` | Retrospective analysis, backtest, attribution, synthesis, or unaudited replay result. | Historical description and hypotheses. | Forward validation, live execution, or causal fill proof. |
| `E3-audited-replay` | Frozen-tape replay or forensic artifact with independent audit/provenance checks. | Stronger historical accounting and causal-replay evidence within its stated scope. | Executable alpha without arrival proof; live fills; forward persistence. |
| `E4-forward` | Preregistered forward-only paper, gate, runtime, or pre-live evidence. | Forward-period observations and gate state. | A PASS unless a terminal marker exists; production authorization. |
| `E5-live-confirmed` | Account-confirmed live orders/fills with order IDs, partials, rejects, fees, and queue evidence. | Live execution evidence. | Strategy durability without a completed forward/live evaluation. |
| `LIT` | External literature and source notes. | Context and constraints. | Proof that this project's target or strategy works. |
| `META` | READMEs, plans, preregistrations, status files, manifests, and navigation documents. | Scope, intent, and version history. | Standalone empirical evidence. |
| `CODE` | Scripts and tools. | Reproducible method and interface. | Evidence unless actually run and its output preserved. |

**E5 count at this snapshot: zero.** No account-confirmed live fill evidence was found in the indexed scope. The P4 live-evidence audit is `BLOCKED / NOT READY`.

## 5. Status vocabulary

| Status | Meaning |
|---|---|
| `valid` | Usable within its stated scope at the snapshot boundary; not a claim of profitability or forward validity. |
| `superseded` | Replaced by a later version or artifact; retained for audit history. |
| `quarantined` | Explicitly excluded from current conclusions. Do not cite as evidence. |
| `historical-only` | Retrospective evidence; cannot by itself support forward or live claims. |
| `forward-only` | Collected under a forward window or forward-status process; not historical confirmation. |

A file can be historically important and still be `historical-only` or `quarantined`. Status is about permissible use, not whether the file should be preserved.

## 6. Snapshot counts

**Manifest rows:** `9,761`  
**Non-archive files under `data/research/**`:** `9,704`  
**Top-level research documents:** `10`  
**Target/replay/gate scripts:** `47`

### By category

| Category | Files |
|---|---:|
| `data-collection` | 1,544 |
| `execution-queue` | 1,226 |
| `forward-tests` | 70 |
| `leakage-backtest-audit` | 5,078 |
| `ledger-accounting` | 958 |
| `live-evidence` | 41 |
| `other` | 12 |
| `price-band-research` | 751 |
| `target-mechanism` | 81 |
| **Total** | **9,761** |

### By evidence level

| Evidence level | Files |
|---|---:|
| `E0-excluded` | 6,910 |
| `E1-raw` | 65 |
| `E2-historical` | 2,506 |
| `E3-audited-replay` | 164 |
| `E4-forward` | 24 |
| `E5-live-confirmed` | 0 |
| `LIT` | 13 |
| `META` | 32 |
| `CODE` | 47 |
| **Total** | **9,761** |

### By status

| Status | Files |
|---|---:|
| `valid` | 64 |
| `superseded` | 19 |
| `quarantined` | 6,910 |
| `historical-only` | 2,750 |
| `forward-only` | 18 |
| **Total** | **9,761** |

### Category × evidence level

| Category | CODE | E0 | E1 | E2 | E3 | E4 | E5 | LIT | META | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `data-collection` | 1 | 1,484 | 59 | 0 | 0 | 0 | 0 | 0 | 0 | 1,544 |
| `execution-queue` | 10 | 205 | 0 | 1,011 | 0 | 0 | 0 | 0 | 0 | 1,226 |
| `forward-tests` | 8 | 13 | 0 | 1 | 0 | 21 | 0 | 0 | 27 | 70 |
| `leakage-backtest-audit` | 3 | 4,737 | 0 | 174 | 164 | 0 | 0 | 0 | 0 | 5,078 |
| `ledger-accounting` | 10 | 469 | 6 | 473 | 0 | 0 | 0 | 0 | 0 | 958 |
| `live-evidence` | 0 | 0 | 0 | 37 | 0 | 3 | 0 | 0 | 1 | 41 |
| `other` | 0 | 0 | 0 | 8 | 0 | 0 | 0 | 0 | 4 | 12 |
| `price-band-research` | 7 | 2 | 0 | 742 | 0 | 0 | 0 | 0 | 0 | 751 |
| `target-mechanism` | 8 | 0 | 0 | 60 | 0 | 0 | 0 | 13 | 0 | 81 |
| **Total** | **47** | **6,910** | **65** | **2,506** | **164** | **24** | **0** | **13** | **32** | **9,761** |

The large `E0-excluded` count is mostly preserved raw quarantine payloads, logs, and replay directories. File count is not evidentiary weight.

## 7. How to use the index

1. Start with the question in `ARCHIVE_INDEX.md`, not with a promising headline number.
2. Check the artifact's evidence level and status before citing it.
3. Use `ARCHIVE_MANIFEST.tsv` to locate every file, verify hashes, and see the full classification.
4. Treat `E0-excluded` and `quarantined` as audit history only.
5. Treat `E1-raw`, `E2-historical`, and `E3-audited-replay` as historical evidence unless a separate forward gate says otherwise.
6. Treat `E4-forward` as provisional and forward-only; a `WAIT` report is not a terminal PASS.
7. Do not cite any file as live evidence unless it is `E5-live-confirmed`. There are no such files in this snapshot.
8. For the current research decision, read in this order:
   - `README.md` (current status)
   - `PLAN.md` §13 (current research plan)
   - `FINDINGS.md` §§589–590 (v4 launch and pilot)
   - `data/research/target_truth_2026-10-30/SYNTHESIS.md`
   - `data/research/target_replication_2026-10-30/STATUS.md`
   - `data/research/target_replication_2026-10-30/P3_GATE_STATUS.md`

## 8. Manifest contract

`ARCHIVE_MANIFEST.tsv` has the columns:

```text
path    bytes    mtime_utc    sha256    category    evidence_level    status
```

- `path` is relative to the repository root.
- Rows are sorted by `path` using UTF-8 byte order.
- `bytes` is the exact file size in decimal bytes.
- `mtime_utc` is the filesystem modification time in UTC, second precision.
- `sha256` is the lowercase SHA-256 of the file's full byte contents.
- The three archive files are excluded to avoid self-reference:
  - `data/research/target_logic_2026-11-01/archive/ARCHIVE_README.md`
  - `data/research/target_logic_2026-11-01/archive/ARCHIVE_INDEX.md`
  - `data/research/target_logic_2026-11-01/archive/ARCHIVE_MANIFEST.tsv`

## 9. Known limitations

1. **Snapshot, not continuous capture.** `data/research/target_logic_2026-11-01/` was an active study directory during archive creation. Files added after the snapshot boundary are not represented.
2. **Classification is path-led.** The manifest assigns one category, evidence level, and status per file. A directory can contain mixed-quality artifacts; the index therefore cites key artifacts rather than treating a whole directory as uniformly valid.
3. **Most files were not independently re-derived.** This work verified bytes and metadata, not the statistical or economic correctness of every JSON/log payload.
4. **Quarantine dominates the file count.** Roughly 71% of manifest rows are `E0-excluded`. That reflects preserved failure volume, not the amount of usable evidence.
5. **Target accounting is not a reconciled cash ledger.** The best-supported target P&L is API/mark-to-market and sampled-activity based. P0 remains `NARROW CAPTURE-COMPLETE / FULL LEDGER PARTIAL OPEN`.
6. **The target result is positive but not durable-proven.** The credible six-month economic range is approximately `+$31.7K` to `+$33.6K`; removing each month's top 1% conditions turns the all-mark result negative. Pair lock and clean NO carry are the repeatable candidates; residual/tail is a concentrated amplifier.
7. **Frozen replay is historical evidence.** Arrival proof sharply reduces historical fills and edge. The known frozen tape also has a documented Toronto market truncation; it does not affect the audited 37-window fill set, but it means the tape is not an unconditional full-market print record.
8. **Forward v4 is not a PASS.** The formal target-like arm started at `2026-10-31T15:00:00Z` and the first gate state is `WAIT (0.0/30d)`. The 24h/72h pilot is an early checkpoint, not a replacement for the 30-day gate.
9. **No live evidence.** P4 reports zero credentials, zero account-confirmed fills, zero exchange order IDs, and no queue-position observations. `E5-live-confirmed` is empty.
10. **External literature is abstract-level.** The 13 `LIT` files are source records and a targeted review, not full-paper replication or a systematic review.
11. **Top-level documents are cumulative.** `FINDINGS.md` and `PLAN.md` retain historical sections. The latest dated sections and the current-status banners control; older sections are historical-only.
12. **mtime is not a trusted creation clock.** It is filesystem metadata and can change independently of content.

## 10. Verification record

- Inventory, SHA-256 generation, and independent hash recheck: `9,761 manifest rows independently rehashed; 0 mismatches; inventory unchanged before and after hashing`.
- Unreadable files: `0`.
- Missing requested top-level documents: `0`.
- Missing requested scripts: `0`.
- Symlinks under `data/research/**`: `0` at inventory time.
- Manifest self-reference: excluded as specified.

This record is descriptive of the snapshot. It does not certify the research conclusions themselves.

## 11. Final snapshot (2026-11-01)

The earlier verified snapshot above is preserved. The completed event-level
target-logic study adds a final additive snapshot:

- `FINAL_ARCHIVE_SNAPSHOT.md` — final snapshot metadata and counts;
- `FINAL_ARCHIVE_MANIFEST.tsv` — 9,773 current files, including the new
  analysis, literature, infrastructure review, strategy design, preregistration,
  and pilot result.

The final snapshot reuses 9,760 unchanged verified hashes and rehashes the 13
new or changed files. It has zero duplicate paths and deterministic UTF-8 path
sort. It is still a filesystem snapshot, not a methodological certification.
