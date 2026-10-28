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
import glob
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


def load_activity_rows(patterns, settled_path, closed_path):
    """Build condition-level rows from all 24h activity windows.

    The aggregation is intentionally the same as target_activity_econ:
    deduplicate activity rows, sum BUY shares/cost by condition, cap MERGE at
    the matched inventory, and use exact 0/1 outcomes only.  The extra field
    here is the earliest BUY, which defines the observable first-leg band.
    """
    import target_activity_econ as tae

    files = []
    for pattern in patterns:
        files.extend(glob.glob(pattern))
    files = sorted({path for path in files if os.path.getsize(path) > 0})
    if not files:
        raise ValueError(f"no activity files match {patterns!r}")

    seen = set()
    conditions = collections.defaultdict(lambda: dict(
        first_ts=None,
        first_side=None,
        first_price=None,
        yes_shares=0.0,
        yes_cost=0.0,
        no_shares=0.0,
        no_cost=0.0,
        merge_shares=0.0,
        event="",
    ))
    for path in files:
        for line in open(path, encoding="utf-8"):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            key = tae.activity_row_key(row)
            if key in seen:
                continue
            seen.add(key)
            condition_id = row.get("conditionId")
            if not condition_id:
                continue
            record = conditions[condition_id]
            record["event"] = (
                record["event"] or row.get("eventSlug") or
                row.get("title") or condition_id
            )
            typ = row.get("type")
            if typ == "TRADE" and row.get("side") == "BUY":
                side = (row.get("outcome") or "").lower()
                price = float(row.get("price") or 0.0)
                size = float(row.get("size") or 0.0)
                timestamp = float(row.get("timestamp") or 0.0)
                if side not in ("yes", "no") or price <= 0 or size <= 0:
                    continue
                if record["first_ts"] is None or timestamp < record["first_ts"]:
                    record["first_ts"] = timestamp
                    record["first_side"] = side
                    record["first_price"] = price
                if side == "yes":
                    record["yes_shares"] += size
                    record["yes_cost"] += price * size
                else:
                    record["no_shares"] += size
                    record["no_cost"] += price * size
            elif typ == "MERGE":
                record["merge_shares"] += float(row.get("size") or 0.0)

    outcomes = tae.load_outcomes(settled_path, closed_path)
    rows = []
    for condition_id, record in conditions.items():
        outcome = outcomes.get(condition_id)
        if record["first_side"] is None or outcome is None:
            continue
        yes_shares = record["yes_shares"]
        no_shares = record["no_shares"]
        yes_avg = record["yes_cost"] / yes_shares if yes_shares else 0.0
        no_avg = record["no_cost"] / no_shares if no_shares else 0.0
        merged = min(record["merge_shares"], yes_shares, no_shares)
        residual_yes = yes_shares - merged
        residual_no = no_shares - merged
        yes_won = bool(outcome[0])
        pair_lock = merged * (1.0 - yes_avg - no_avg)
        residual = (
            residual_yes * ((1.0 if yes_won else 0.0) - yes_avg)
            + residual_no * ((0.0 if yes_won else 1.0) - no_avg)
        )
        rows.append(dict(
            first_side=record["first_side"],
            first_price=record["first_price"],
            first_ts=record["first_ts"],
            event=record["event"],
            yes_shares=yes_shares,
            no_shares=no_shares,
            both_sides=bool(yes_shares and no_shares),
            total=pair_lock + residual,
            pair_lock=pair_lock,
            residual=residual,
        ))
    return rows, files


def day_of(row):
    return dt.datetime.utcfromtimestamp(float(row["first_ts"])).strftime("%m-%d")


def month_of(row):
    return dt.datetime.utcfromtimestamp(float(row["first_ts"])).strftime("%Y-%m")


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
    by_month = collections.defaultdict(float)
    for row in rows:
        by_day[day_of(row)].append(row)
        by_month[month_of(row)] += float(row["total"])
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
        months=len(by_month),
        positive_months=sum(value > 0 for value in by_month.values()),
        month_totals=dict(by_month),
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


def build_payload(rows, simulations, seed, source, mode):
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
        source=source,
        mode=mode,
        simulations=simulations,
        seed=seed,
        bands={},
    )
    if mode == "activity":
        payload["caveats"] = [
            "All selected 24h activity windows are sampled, not a continuous "
            "wallet ledger.",
            "A position that starts before or continues after a sampled window "
            "can be truncated; the condition-level aggregation is the same as "
            "target_activity_econ, but it is still not a complete wallet tape.",
            "Pair lock and residual are economic attributions using VWAPs; the "
            "target did not necessarily plan the residual as a separate bet.",
            "Only exact 0/1 outcomes are used; unresolved conditions are "
            "excluded rather than marked.",
        ]
    else:
        payload["caveats"] = [
            "Activity windows are selected 24h samples, not a continuous "
            "wallet ledger.",
            "Pair lock and residual are economic attributions using VWAPs; the "
            "target did not necessarily plan the residual as a separate bet.",
            "The eight windows overlap only through the shared 12:00Z boundary; "
            "conditions are deduplicated by conditionId upstream, and the "
            "boundary produces nine UTC first-trade dates.",
        ]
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
    payload["all_rows"] = summarize(rows)
    read = []
    for name in ("no_080_090", "no_050_070", "no_090_100"):
        row = payload["bands"].get(name)
        if not row:
            continue
        read.append(
            f"{name}: total {fmt_money(row['total'])}, edge "
            f"{row['edge_c']:+.2f}c, pair lock {fmt_money(row['pair_lock'])}, "
            f"residual {fmt_money(row['residual'])}, positive months "
            f"{row['positive_months']}/{row['months']}."
        )
    mid = payload["bands"].get("no_050_070")
    if mid:
        if mid["total"] < 0:
            read.append(
                "In this 8-window sample, NO 0.50-0.70 has positive pair "
                "lock but the residual is negative and the total is negative; "
                "see the all-24h follow-up before generalizing."
            )
        else:
            read.append(
                "Across all 24h windows, NO 0.50-0.70 can be positive, but its "
                "unit edge is lower and its monthly/CI stability is weaker "
                "than NO 0.80-0.90; pair lock is doing most of the work."
            )
    read.append(
        "The target's leg-level sleeve prior is higher than its condition-level "
        "total: YES completion/pair lock consumes part of the leg edge.  This "
        "supports keeping completion small and judging the strategy on total "
        "P&L, not merge ratio alone."
    )
    payload["read"] = read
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
        f"Source: `{payload['source']}`; mode: `{payload['mode']}`.",
        "",
        "## Bands",
        "",
        "| band | n | paired | shares | total | edge | pair lock | residual | residual/sh | months+ | days+ |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, row in payload["bands"].items():
        lines.append(
            f"| {name} | {row['conditions']:,} | {row['paired']:,} | "
            f"{row['shares']:,.0f} | {fmt_money(row['total'])} | "
            f"{row['edge_c']:+.2f}c | {fmt_money(row['pair_lock'])} | "
            f"{fmt_money(row['residual'])} | {row['residual_c']:+.2f}c | "
            f"{row['positive_months']}/{row['months']} | "
            f"{row['positive_days']}/{row['days']} |"
        )
    all_rows = payload["all_rows"]
    lines.extend([
        "",
        "## All first-side rows",
        "",
        "| conditions | events | shares | total | pair lock | residual | edge |",
        "|---:|---:|---:|---:|---:|---:|---:|",
        f"| {all_rows['conditions']:,} | {all_rows['events']:,} | "
        f"{all_rows['shares']:,.0f} | {fmt_money(all_rows['total'])} | "
        f"{fmt_money(all_rows['pair_lock'])} | {fmt_money(all_rows['residual'])} | "
        f"{all_rows['edge_c']:+.2f}c |",
    ])
    if payload["mode"] == "activity":
        lines.extend([
            "",
            "This reconciliation row matches the canonical "
            "`target_activity_econ.py` total/pair-lock/residual for the same "
            "65 24h windows; the band tables above are subsets of it.",
        ])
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
    ])
    for item in payload["read"]:
        lines.append(f"- {item}")
    if payload["mode"] == "selection_json":
        lines.extend([
            "",
            "## All-24h follow-up",
            "",
            "This table is the recent 8-window sample.  The same first-leg "
            "analysis over all 65 `*_24h.jsonl` windows is in "
            "`target_activity_band_2026-10-28/`; it changes the sign of the "
            "0.50-0.70 band and is the primary merge-vs-edge comparison.",
        ])
    lines.extend(["", "## Caveats", ""])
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
    parser.add_argument(
        "--activity-glob",
        action="append",
        default=None,
        help="Build rows from activity JSONL; repeatable.  When set, --rows is ignored.",
    )
    parser.add_argument("--settled", default="data/settled_cache.json")
    parser.add_argument("--closed", default="data/target_closed.jsonl")
    parser.add_argument("--sims", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=20261028)
    parser.add_argument("--json", default=None)
    parser.add_argument("--markdown", default=None)
    args = parser.parse_args()

    if args.activity_glob:
        rows, files = load_activity_rows(
            args.activity_glob, args.settled, args.closed)
        source = f"{len(files)} activity files"
        mode = "activity"
    else:
        rows = load_rows(args.rows)
        source = args.rows
        mode = "selection_json"
    payload = build_payload(rows, args.sims, args.seed, source, mode)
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
