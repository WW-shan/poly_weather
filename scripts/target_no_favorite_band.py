#!/usr/bin/env python3
"""Compare the target's first-leg NO bands on the activity-window sample.

The target's long-run ledger is dominated by paired conditions, but the first
leg's price band is observable before the second leg exists.  This script asks
whether the target's own NO 0.80-0.90 band is profitable for the same reason as
our low85 carry (residual/settlement), or whether it is a pair-lock effect.

Input is the machine-readable output of ``target_pair_selection.py``.  The
script is descriptive and does not promote a new arm.

Run:
  python3 scripts/target_no_favorite_band.py \
    --rows data/research/end_horizon/target_pair_selection_8w_2026-10-27.json \
    --json data/research/end_horizon/target_no_favorite_band_2026-10-28/summary.json \
    --markdown data/research/end_horizon/target_no_favorite_band_2026-10-28/README.md
"""

import argparse
import collections
import datetime as dt
import json
import math
import os
import random
import statistics


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def _quantile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(fraction * (len(ordered) - 1))))
    return ordered[index]


def load_rows(path):
    document = json.load(open(path, encoding="utf-8"))
    rows = document.get("rows")
    if not isinstance(rows, list):
        raise ValueError(f"{path}: no row list")
    return rows


def day_of(row):
    return dt.datetime.utcfromtimestamp(float(row["first_ts"])).strftime("%m-%d")


def in_band(row, low, high):
    return (
        row.get("first_side") == "no"
        and low <= float(row["first_price"]) < high
    )


def summarize(rows):
    shares = sum(float(row["yes_shares"]) + float(row["no_shares"]) for row in rows)
    total = sum(float(row["total"]) for row in rows)
    pair_lock = sum(float(row["pair_lock"]) for row in rows)
    residual = sum(float(row["residual"]) for row in rows)
    by_day = collections.defaultdict(list)
    for row in rows:
        by_day[day_of(row)].append(row)
    day_totals = {
        day: sum(float(row["total"]) for row in cohort)
        for day, cohort in by_day.items()
    }
    return dict(
        conditions=len(rows),
        paired=sum(bool(row["both_sides"]) for row in rows),
        events=len({row["event"] for row in rows}),
        shares=shares,
        total=total,
        pair_lock=pair_lock,
        residual=residual,
        edge_c=(total / shares * 100.0) if shares else None,
        residual_c=(residual / shares * 100.0) if shares else None,
        days=len(day_totals),
        positive_days=sum(value > 0 for value in day_totals.values()),
        day_totals=day_totals,
    )


def event_bootstrap(rows, metric, simulations, seed):
    values = collections.defaultdict(float)
    for row in rows:
        values[row["event"]] += float(row[metric])
    samples = list(values.values())
    if not samples:
        return None
    rng = random.Random(seed)
    draws = []
    for _ in range(simulations):
        draws.append(sum(samples[rng.randrange(len(samples))] for _ in samples))
    draws.sort()
    return dict(
        events=len(samples),
        observed=sum(samples),
        p025=_quantile(draws, 0.025),
        p975=_quantile(draws, 0.975),
        negative_fraction=sum(value < 0 for value in draws) / len(draws),
    )


def fmt_money(value):
    return "n/a" if value is None else f"{value:+,.1f}"


def fmt_pct(value):
    return "n/a" if value is None else f"{value:.1%}"


def build_payload(rows, simulations, seed):
    definitions = {
        "no_080_090": lambda row: in_band(row, 0.80, 0.90),
        "no_080_085": lambda row: in_band(row, 0.80, 0.85),
        "no_085_090": lambda row: in_band(row, 0.85, 0.90),
        "no_090_100": lambda row: in_band(row, 0.90, 1.00),
        "no_050_070": lambda row: in_band(row, 0.50, 0.70),
        "no_080_090_paired": lambda row: (
            in_band(row, 0.80, 0.90) and bool(row["both_sides"])
        ),
        "no_080_090_unpaired": lambda row: (
            in_band(row, 0.80, 0.90) and not bool(row["both_sides"])
        ),
    }
    payload = dict(
        source="target_pair_selection_8w_2026-10-27.json",
        simulations=simulations,
        seed=seed,
        bands={},
        caveats=[
            "Activity windows are selected 24h samples, not a continuous "
            "wallet ledger.",
            "Pair lock and residual are economic attributions using VWAPs; the "
            "target did not necessarily plan the residual as a separate bet.",
            "The eight windows overlap only through the shared 12:00Z boundary; "
            "conditions are deduplicated by conditionId upstream, and the "
            "boundary produces nine UTC first-trade dates.",
        ],
    )
    for name, predicate in definitions.items():
        cohort = [row for row in rows if predicate(row)]
        if not cohort:
            continue
        summary = summarize(cohort)
        summary["bootstrap"] = {
            metric: event_bootstrap(cohort, metric, simulations, seed)
            for metric in ("total", "residual")
        }
        payload["bands"][name] = summary
    return payload


def write_markdown(path, payload):
    lines = [
        "# Target first-leg NO bands (2026-10-28)",
        "",
        "## Question",
        "",
        "Does the target's own first-leg NO 0.80-0.90 band earn through "
        "pair lock, or through residual/settlement like our low85 carry?  "
        "The first-leg price is observable before completion, so this is a "
        "cleaner comparison than looking only at the target's aggregate P&L.",
        "",
        "## Bands",
        "",
        "| band | n | paired | shares | total | edge | pair lock | residual | residual/sh | days+ |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, row in payload["bands"].items():
        lines.append(
            f"| {name} | {row['conditions']:,} | {row['paired']:,} | "
            f"{row['shares']:,.0f} | {fmt_money(row['total'])} | "
            f"{row['edge_c']:+.2f}c | {fmt_money(row['pair_lock'])} | "
            f"{fmt_money(row['residual'])} | {row['residual_c']:+.2f}c | "
            f"{row['positive_days']}/{row['days']} |"
        )
    lines.extend([
        "",
        "## Event-cluster bootstrap",
        "",
        "| band | metric | observed | 95% CI | negative paths |",
        "|---|---|---:|---:|---:|",
    ])
    for name, row in payload["bands"].items():
        for metric, boot in row["bootstrap"].items():
            lines.append(
                f"| {name} | {metric} | {fmt_money(boot['observed'])} | "
                f"[{fmt_money(boot['p025'])}, {fmt_money(boot['p975'])}] | "
                f"{fmt_pct(boot['negative_fraction'])} |"
            )
    lines.extend([
        "",
        "## Read",
        "",
        "- The target's own NO 0.80-0.90 first-leg band is positive overall, "
        "and almost all of it is residual rather than pair lock.",
        "- The target's NO 0.50-0.70 band has positive pair lock but negative "
        "residual, and is negative overall.  More merge in that band did not "
        "make it safe.",
        "- This supports the current low85 carry direction.  It does not prove "
        "that our fill rate, queue position, or settlement coverage matches "
        "the target; those still need forward paper fills.",
        "",
        "## Caveats",
        "",
    ])
    for caveat in payload["caveats"]:
        lines.append(f"- {caveat}")
    lines.append("")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--rows",
        default="data/research/end_horizon/target_pair_selection_8w_2026-10-27.json",
    )
    parser.add_argument("--sims", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=20261028)
    parser.add_argument("--json", default=None)
    parser.add_argument("--markdown", default=None)
    args = parser.parse_args()

    rows = load_rows(args.rows)
    payload = build_payload(rows, args.sims, args.seed)
    if args.json:
        parent = os.path.dirname(args.json)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=1)
            handle.write("\n")
    if args.markdown:
        parent = os.path.dirname(args.markdown)
        if parent:
            os.makedirs(parent, exist_ok=True)
        write_markdown(args.markdown, payload)
    print(json.dumps(payload["bands"], indent=1))


if __name__ == "__main__":
    main()
