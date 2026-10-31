# Exploratory Target-Logic Scripts

> **Status: post-hoc exploratory archive. Not preregistered. Not proof.**
>
> Nothing in this directory changes the frozen pilot result of **net -$4.52**.
> The production decision remains **NO-GO**.

## Purpose

This directory preserves exploratory scripts that were written after the
preregistered event-range pair-assembly pilot. They were used to probe
alternative interpretations of the target's inventory logic and to identify
what should be tested next.

The scripts are archived **verbatim** from `/tmp` so that the exploratory work
is inspectable instead of disappearing with ephemeral files. They are not
production entry points, are not part of the frozen experiment, and have not
been promoted to a trading strategy.

## Contents

- `scripts/complement_basket.py` - buy NO on the complement of a selected
  five-bucket range and examine guaranteed-basket edge versus
  outcome-dependent P&L.
- `scripts/conditional_complete_set.py` - require an immediately executable
  opposite ask after a first-leg fill, with pair cost at most 1 minus edge.
- `scripts/edge_middle_pilot.py` - post-hoc split of the selected range into
  edge and middle positions, reusing the pilot simulator.
- `scripts/top_edge_no_carry.py` - buy only the top-edge bucket's NO and hold to
  settlement.
- `EXPLORATION_MANIFEST.tsv` - byte counts, SHA-256 hashes, sources, and status
  for the archived artifacts. The manifest does not hash itself.

See `../analysis/EXPLORATION_LOG.md` for the recorded results and
interpretation boundaries.

## Provenance

- Archived: 2026-11-01.
- Source location: `/tmp/complement_basket.py`,
  `/tmp/conditional_complete_set.py`, `/tmp/edge_middle_pilot.py`, and
  `/tmp/top_edge_no_carry.py`.
- The copies are byte-for-byte identical to the source files at archive time;
  this is checked with `cmp` and SHA-256.
- The scripts use repository-relative research modules and data. They are
  preserved for audit and reproduction, not as supported production code.

## Interpretation boundary

Every result produced by these scripts is **post-hoc**, **not preregistered**,
and **not proof** of a durable edge. In particular:

- the scripts reuse the same small 41-event pilot universe and were selected
  after observing that universe;
- the edge/middle split is a post-hoc decomposition, not an independent
  strategy test;
- the complement basket result is outcome-dependent and has no positive
  guaranteed edge in the observed sample;
- the conditional complete-set probe found no executable pairs;
- the top-edge NO carry result is small, fee-fragile, and not a validated
  carry strategy;
- the scripts do not establish conversion-aware performance, queue accuracy,
  arrival proof, or account-confirmed fills.

The original preregistered pilot remains the controlling result:

| metric | value |
|---|---:|
| net P&L | **-$4.52** |
| unit edge | -0.057c/share |
| event-bootstrap 95% CI | [-$53.34, +$45.67] |
| verdict | STOP / INCONCLUSIVE |

Do not treat any positive exploratory slice as a profitable strategy or as
permission to trade live.
