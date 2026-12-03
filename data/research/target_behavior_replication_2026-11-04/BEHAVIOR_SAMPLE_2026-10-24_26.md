# Extended Target Behavior Sample — 2026-10-24..26

- **Status:** descriptive behavioral evidence; no PnL.
- **Production:** NO-GO.
- **Purpose:** test whether the Stage A conclusion survives a larger,
  non-overlapping target-activity sample and measure the first-leg layer.
- **Builder:** `scripts/target_behavior_sample.py`
- **Builder tests:** `scripts/test_target_behavior_sample.py` (7 passed).

## What was built

The sample uses every local `data/activity_windows/*.jsonl` file, filters to
the target wallet and dates 2026-10-24 through 2026-10-26, deduplicates
overlapping windows, and keeps the earliest observed BUY per condition.

It is deliberately P&L-free:

- no settlement winner;
- no final price;
- no realized PnL;
- no future book in the decision-time snapshot.

Static `data/target_events/*.json` metadata is preferred. For missing event
metadata, the builder reconstructs the ladder from `data/tape/universe_hist.jsonl`
and records whether the chosen ladder was available before the cutoff or only
as a later full-ladder snapshot.

## Sample counts

| item | value |
|---|---:|
| target events kept | **177** |
| target conditions | **800** |
| raw target BUY rows | **812** |
| dropped events | 2 |
| drop reason | missing target conditions in available metadata |

Metadata sources:

| source | events |
|---|---:|
| static metadata | 38 |
| full-ladder reconstruction | 102 |
| pre-cutoff universe snapshot | 37 |

The 102 full-ladder reconstructions are the main limitation: membership is
complete enough to compare ranges, but it is not a claim that every market was
visible at the earliest target BUY. They are flagged in
`behavior_sample_2026-10-24_26/sample_summary.json`.

## Selection replication result

At >=50% decision-time book coverage, **82 events** are analyzable:

| metric | value |
|---|---:|
| mean decision-time book coverage | 72.1% |
| target selected set contiguous | **87.8%** |
| top-k by YES mid with oracle `k`: exact | **63.2%** |
| top-k by YES mid with oracle `k`: mean IoU | 0.833 |
| top-k by YES mid with oracle `k`: target coverage | 88.3% |
| fixed top-5: exact | 17.5% |
| fixed top-5: target coverage | 92.7% |
| center-on-max with oracle `k`: exact | 54.2% |
| center-on-max with oracle `k`: mean IoU | 0.784 |

This is the same structural pattern as the 10/14–22 sample:

- the range is mostly contiguous;
- the target set almost always contains the maximum YES mid;
- oracle `k` + top-k is useful but not exact;
- fixed top-5 is not the target rule;
- larger `k` events are not recovered by top-k at all.

The lower contiguity rate (87.8% vs 99.0% in the earlier sample) is not treated
as a target-policy discovery. It is consistent with the fact that the selected
set is the union of observed BUY fills across multiple windows and that some
target conditions are absent from the reconstructed ladder. It is a data
quality signal, not a reason to fit a non-contiguous policy.

## First-leg behavior

On the 800 target conditions with a valid event end time:

| metric | value |
|---|---:|
| observed-price side mapping (`YES <= 0.50`, else `NO`) | **94.4%** |
| causal pre-trade YES-mid side accuracy | **50.9%** |
| rows with a causal book | 639 / 800 (79.9%) |
| median first size | **5 shares** |
| p90 first size | 8 shares |
| median time to resolution | **37.7h** |
| p10–p90 time to resolution | 22.1–48.2h |
| first legs in 24–48h window | **75.6%** |

The 94.4% observed-price figure is a **price-side consistency identity**, not a
causal side model. The pre-trade-mid replay is chance-level: the target often
buys NO while YES mid is below 0.5, and often buys YES while YES mid is also
below 0.5. Side is more likely a fill outcome from two-sided quoting than a
freely chosen side; see `SIDE_IS_FILL_DETERMINED.md`.

Side match by first-price band:

| first price band | rows | rule match |
|---|---:|---:|
| 0.0–0.1 | 199 | 100.0% |
| 0.1–0.2 | 41 | 100.0% |
| 0.2–0.3 | 31 | 100.0% |
| 0.3–0.4 | 72 | 95.8% |
| 0.4–0.5 | 65 | 63.1% |
| 0.5–0.6 | 57 | 71.9% |
| 0.6–0.7 | 57 | 98.2% |
| 0.7–0.8 | 76 | 98.7% |
| 0.8–0.9 | 86 | 100.0% |
| 0.9–1.0 | 116 | 100.0% |

The observed-price table is descriptive only. First-leg size and timing are
behaviorally supported; first-leg side is not. The Stage B side gate is
**DATA_BLOCKED**, and these results do not establish profitability or execution
quality.

## Interpretation

1. The larger sample does **not** rescue Stage A's exact static-range model.
2. It strengthens the conclusion that the final set is an outcome of a
   sequential BUY/completion/inventory process, not a single `k` decision.
3. It supports a **Stage B fill-process replay** for size and timing, but side
   replication needs order submission, cancel/replace, and queue-position data
   that the public fills do not contain.
4. It does **not** support a PnL run from the Stage A model.
5. It does **not** make 10/24–26 a pristine economic holdout; earlier economic
   research already touched this period and the reconstructed ladders are not
   decision-time complete.

## Reproduce

```bash
python3 scripts/target_behavior_sample.py \
  --activity 'data/activity_windows/*.jsonl' \
  --static-metadata 'data/target_events/*.json' \
  --universe-hist data/tape/universe_hist.jsonl \
  --start-date 2026-10-24 \
  --end-date 2026-10-26 \
  --output-dir data/research/target_behavior_replication_2026-11-04/behavior_sample_2026-10-24_26 \
  --min-buckets 6
```

Then run the causal selection analysis:

```bash
/Users/ww/Project/crypto-alpha-portfolio/.venv/bin/python scripts/target_selection_match.py \
  --metadata data/research/target_behavior_replication_2026-11-04/behavior_sample_2026-10-24_26/metadata.json \
  --target-rows data/research/target_behavior_replication_2026-11-04/behavior_sample_2026-10-24_26/target_rows.json \
  --books data/tape/books.jsonl \
  --empty-books data/tape/books_empty.jsonl \
  --output-json data/research/target_behavior_replication_2026-11-04/behavior_sample_2026-10-24_26/selection_match_coverage50/result.json \
  --output-markdown data/research/target_behavior_replication_2026-11-04/behavior_sample_2026-10-24_26/selection_match_coverage50/README.md \
  --min-coverage 0.5 --max-age 3600
```

## Artifacts

- `behavior_sample_2026-10-24_26/target_rows.json`
- `behavior_sample_2026-10-24_26/metadata.json`
- `behavior_sample_2026-10-24_26/sample_summary.json`
- `behavior_sample_2026-10-24_26/selection_match_coverage50/result.json`
- `behavior_sample_2026-10-24_26/selection_match_coverage50/README.md`
- `behavior_sample_2026-10-24_26/first_leg_replay/result.json`
- `behavior_sample_2026-10-24_26/first_leg_replay/README.md`
- `scripts/target_first_leg_replay.py`
- `scripts/test_target_first_leg_replay.py`
