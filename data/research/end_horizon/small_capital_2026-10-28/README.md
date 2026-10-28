# Small-capital scaling evidence (2026-10-28)

> **2026-10-29 realized-drawdown correction:** the 6.9% `$68.96` clean-six
> figure below is mark-to-market.  Booking only definite final settlements,
> the 1K q25/low20 clean-six 2x worst **single-window** drawdown is
> **$57.20 / 5.72%**, with 28 losing settled markets; one window went
> `-$25.50` and was `$45.45` below starting cash intra-window.  OOS b22+b23
> worst-window drawdown is **$35.92 / 3.59%** at 2x and **$32.91 / 3.29%**
> at 4x (4x has one negative window).  The old stitched-path values
> `$86.53 / 8.65%` and `$52.00 / 5.20%` are diagnostics, not account
> drawdowns.  This profile is a smoke test and is not no-loss.
> See `../realized_drawdown_2026-10-29/README.md`.

## Question

Can the current `low85 at-cap 3c` candidate run at `$1K`, or does scaling
down break the edge?  The answer matters because the operator asked for the
minimum safe test size, and because the running `$1K` paper arm is a
different (non-at-cap) profile.

## Profiles tested

| profile | exposure | event cap | q size | low size | at-cap |
|---|---:|---:|---:|---:|---|
| `$1K q25/low20` | $1,000 | $67 | 25 / 10 / 5 | 20 | yes |
| `$1K 75/50` | $1,000 | $67 or $100 | 50 / 16 / 5 | 75 | yes |
| `$5K q200/low250` | $5,000 | $500 | 200 / 67 / 5 | 250 | yes |
| `$7.5K baseline` | $7,500 | $500 | 200 / 67 / 5 | 250 | yes |

All runs use the frozen tape, frozen p_yes, `--mid-hist-mode cycle`,
30-second cycles, 300-second book age, 2×/4× FIFO, weather gate, and the
supplemental settlement cache.  `maxDD` below is the formal last-mid value,
not the stale-book flat mark.

## `$1K q25/low20` (the scaled smoke profile)

The six clean-six payloads are the already-archived
`merge_edge_atcap_2026-10-27/raw/cap1000_atcap3c/` set.  I re-audited them
with the same supplemental settlement inputs: **6/6 OK**.

| scope | total | buy shares | edge | fills | worst last-mid maxDD | positive |
|---|---:|---:|---:|---:|---:|---:|
| clean-six 2× | **+$385.0386** | 6,037.010 | **6.378c** | 552 | **$68.96 (6.9%)** | 5/6 |
| OOS b22+b23 2× | **+$77.0139** | 1,383.404 | **5.567c** | 154 | **$33.59 (3.4%)** | 2/2 |
| OOS b22+b23 4× | **+$53.3607** | 840.877 | **6.346c** | 84 | **$50.20 (5.0%)** | 1/2 |

The OOS split is b22 **+$57.04** and b23 **+$19.97** at 2×; at 4× b23 is
**−$1.41**.  The profile is risk-small and historically positive, but the
OOS b23 leg no longer has the edge of the full-size arm.

## `$1K 75/50` (larger per-order dose)

This was an exploratory attempt to use the `$67` event cap more fully:
q 50/16/5, low 75.  It did **not** dominate the scaled q25/low20 profile.

| scope | total | edge | fills | worst last-mid maxDD |
|---|---:|---:|---:|---:|
| clean-six, cap $67 | +$287.8271 | 4.413c | 364 | $95.72 |
| clean-six, cap $100 | +$342.5164 | 5.104c | 353 | $144.98 |
| OOS b22+b23, cap $67 | +$149.1083 | 8.509c | 129 | $35.39 |
| OOS b22+b23, cap $100 | +$138.6368 | 7.287c | 126 | $37.62 |

Cap `$150` was also tested on b22/b23 and was worse: `+$109.9113 /
5.555c`.  The larger-order dose is not a free improvement; it trades
clean-six edge for OOS capacity and has a much worse clean-six drawdown.

## `$5K` and `$7.5K` at-cap capacity

| scope | total | buy shares | edge | fills | worst last-mid maxDD |
|---|---:|---:|---:|---:|---:|
| `$5K` OOS 2× | **+$380.5018** | 4,377.596 | **8.692c** | 169 | **$130.49 (2.6%)** |
| `$5K` OOS 4× | **+$300.8322** | 2,845.048 | **10.574c** | 97 | **$117.87 (2.4%)** |
| `$7.5K` OOS 2× | +$381.3316 | 4,505.632 | 8.463c | 187 | $129.75 (1.7%) |
| `$7.5K` OOS 4× | +$303.6808 | 2,882.195 | 10.536c | 97 | $111.02 (1.5%) |

At `$5K`, total OOS is within **$0.83 / $2.85** of the full `$7.5K` arm and
the unit edge is essentially the same.  The `$1K` at-cap OOS is only
**5.57c / 6.35c**, with b23 4× negative.  The break is therefore capital,
not a new strategy hypothesis.

The clean-six `$5K` completion was added on 2026-10-28 after this table:
2× **+$1,324.15 / 6.954c / 638 fills / 5-of-6**, worst last-mid maxDD
**$427.42 (8.55%)**; 4× **+$1,021.47 / 7.745c / 367 fills / 6-of-6**,
worst maxDD **$386.85 (7.74%)**.  Relative to `$7.5K` at-cap clean-six,
`$5K` retains **97.4%/97.1%** of total and **98.5%/98.8%** of unit edge;
the absolute drawdown is essentially unchanged, so the smaller account has a
higher percentage drawdown.  See
`../five_k_clean6_2026-10-28/README.md`; all 12 payloads audit 0 errors.

## Operational status of the existing `$1K` paper arm

The separate non-at-cap arm
`data/shadow_combined_q25_low_s20_c67_lowfirst_8095` is alive (PID 2358),
with **38 fills / 19 positions / cash -$316.76 / eq_mkt +$6.94** at cycle
1742.  Its fill audit is **38 checked, 0 violations, 26 unverifiable
(interval pruned), 0 stale-condition**.  It is not the same profile as the
at-cap OOS above, so its P&L cannot be used to promote at-cap `$1K`.

## Audit

- new small-capital payloads: **28/28 OK, 0 errors** (`audit.json`);
- archived `$1K at-cap` clean-six: **6/6 OK, 0 errors**
  (`atcap_q25_low20/clean6_audit.json`);
- all new payloads checked to use cycle mid-history, the supplemental
  settled cache, coverage 1.0, and zero unknown settlement cost.

## Decision

**`$5K` is the minimum recommended capital for the at-cap candidate.**
`$1K` remains useful for plumbing/fill/parity smoke tests, but its OOS edge
is too low and b23 4× is negative; do not treat it as a smaller equivalent
of the main strategy.  No live/paper parameter changed.  The main candidate
stays `low85 at-cap 3c`; the formal 120h/30d gate is still required.

Evidence: `summary.json`, `audit.json`, `audit.log`, `atcap_q25_low20/`,
`atcap_5k/`, `b/`, `pilot/`.
