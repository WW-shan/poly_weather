# Narrow q-band experiment (2026-10-28)

## Question

The target activity sample says NO 0.85–0.90 is one of the stronger
first-leg bands.  The current q sleeve, however, covers NO 0.80–0.95 with
different sizes.  Does restricting q to 0.85–0.90, or removing only the
0.80–0.85 part, improve the B candidate without changing the low85 sleeve?

This is a single-variable price-band experiment.  The low sleeve stays:

- NO 0.80–0.85, size 250, 24–48h, at-cap 3c.

The q variants are:

| variant | q band | q size | q premium/tail |
|---|---|---:|---|
| baseline | 0.80–0.95 | 200 | 67 @0.90+ / 5 @0.92+ |
| q85-90-50/100/200 | 0.85–0.90 | 50/100/200 | disabled |
| q85-95-100/200 | 0.85–0.95 | 100/200 | 67 / 5 |

All runs use the frozen tape, frozen p_yes, `--mid-hist-mode cycle`, 30s
cycle, 300s book age, 2× FIFO, weather gate, b22/b23 OOS, and the
`supplement_resolution_20261028` settlement cache.

## Results

### q 0.85–0.90 only

| window | config | total | edge | fills | maxDD (flat) |
|---|---|---:|---:|---:|---:|
| b22 | q85-90, 50 | +$46.6301 | 3.458c | 24 | $156.18 |
| b22 | q85-90, 100 | +$46.6301 | 3.458c | 24 | $156.18 |
| b22 | q85-90, 200 | +$46.6301 | 3.458c | 24 | $156.18 |
| b23 | q85-90, 100 | +$186.5758 | 11.955c | 49 | $444.08 |
| **OOS** | **b22+b23, 2×** | **+$233.2059** | **8.016c** | **73** | — |

The three b22 sizes are identical.  The q band, not the requested size, is
the binding constraint: in b22 only two q conditions filled.  b23 looks
stronger, but its result did not survive as a total improvement over the
full q band.

### q 0.85–0.95 (remove only 0.80–0.85)

| window | config | total | edge | fills | maxDD (flat) |
|---|---|---:|---:|---:|---:|
| b22 | q85-95, 100 | +$63.4337 | 4.045c | 50 | $222.78 |
| b22 | q85-95, 200 | +$63.4337 | 4.045c | 50 | $222.78 |
| b23 | q85-95, 200 | +$180.2454 | 7.950c | 128 | $658.94 |
| **OOS** | **b22+b23, 2×** | **+$243.6791** | **6.353c** | **178** | — |

Again, q size 100 and 200 are identical in b22.  Removing q 0.80–0.85 loses
OOS capacity and lowers unit edge.  This is the opposite of a free
improvement from the target's narrower band.

## Comparison with the canonical baseline

| arm | OOS total | OOS edge | OOS fills |
|---|---:|---:|---:|
| baseline q 0.80–0.95 | **+$381.3316** | **8.463c** | 187 |
| q85-90 only | +$233.2059 | 8.016c | 73 |
| q85-95 | +$243.6791 | 6.353c | 178 |

The baseline wins on total, edge, and capacity.  The target's 0.85–0.90
band is real in its own activity sample, but our current q sleeve already
captures the band; replacing the broader q sleeve with a narrow one removes
other profitable fills rather than isolating an untapped edge.

## Audit

`audit_replay.py` checked all **7/7** payloads with the frozen books,
prints, universe, resolution sidecar, and supplemental settled cache:

```
audited=7 failed=0
```

No off-grid, undersized, pair-cap, settlement-coverage, or quote-book
violations.  Raw payloads and logs are in `pilot/`.

## Decision

**Reject all narrow-q variants.**  Do not change q 0.80–0.95 or the low85
at-cap 3c profile.  Do not add a separate 0.85–0.90 sleeve based on this
evidence: at the current queue/fill model, the band is capacity-limited and
already represented in the q sleeve.  Current live/paper parameters stay
unchanged; still **NO-GO**.

Evidence: `summary.json`, `pilot/`, `audit.json`, `audit.log`.
