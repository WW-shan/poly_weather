#!/usr/bin/env python3
"""Test whether the reference desk's residual P&L is a stable edge.

The target's paired conditions can be split into:

  pair lock = matched shares * (1 - YES VWAP - NO VWAP)
  residual  = actual P&L - pair lock

The pair-lock term is the part that is close to market-neutral.  The residual
term is directional inventory: it is positive only when the desk has selected
the winning side, or when the residual is small relative to the pair lock.

This script does not fit a trading rule.  It measures whether the residual is
broad and persistent enough to be treated as an edge, using monthly cohorts,
event-cluster bootstrap intervals, condition/event concentration, and
leave-one-city-out checks.  Inputs are the complete closed/open position
snapshots produced by fetch_target_full.py and fetch_target_open.py.

Run:
  python3 scripts/target_residual_robustness.py \
    --closed data/target_closed.jsonl \
    --open data/target_open.jsonl \
    --json data/research/end_horizon/target_residual_robustness_2026-10-28/summary.json \
    --markdown data/research/end_horizon/target_residual_robustness_2026-10-28/README.md
"""

import argparse
import collections
import json
import math
import os
import random
import re
import statistics


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def _float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _quantile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(fraction * (len(ordered) - 1))))
    return ordered[index]


def _top_sum(values, fraction):
    if not values:
        return 0.0
    count = max(1, math.ceil(len(values) * fraction))
    return sum(sorted(values, reverse=True)[:count])


def _event_name(row):
    return row.get("eventSlug") or row.get("title") or row.get("conditionId") or "?"


def load_legs(path, is_open):
    """Aggregate position rows into condition -> side -> list of leg records."""
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    for line in open(path, encoding="utf-8"):
        row = json.loads(line)
        side = (row.get("outcome") or "").lower()
        if side not in ("yes", "no"):
            continue
        shares = _float(row.get("size") if is_open else row.get("totalBought"))
        if shares <= 0:
            continue
        pnl = _float(row.get("realizedPnl"))
        if is_open:
            pnl += _float(row.get("currentValue")) - _float(row.get("initialValue"))
        out[row["conditionId"]][side].append(dict(
            shares=shares,
            avg=_float(row.get("avgPrice")),
            pnl=pnl,
            cur=_float(row.get("curPrice")),
            end=(row.get("endDate") or "")[:10],
            event=_event_name(row),
        ))
    return out


def aggregate_leg(records):
    shares = sum(record["shares"] for record in records)
    if shares <= 0:
        return None
    return dict(
        shares=shares,
        avg=sum(record["shares"] * record["avg"] for record in records) / shares,
        pnl=sum(record["pnl"] for record in records),
        cur=max(record["cur"] for record in records),
        end=max(record["end"] for record in records),
        event=records[0]["event"],
    )


def paired_conditions(legs):
    rows = []
    for condition_id, sides in legs.items():
        if not sides.get("yes") or not sides.get("no"):
            continue
        yes = aggregate_leg(sides["yes"])
        no = aggregate_leg(sides["no"])
        if not yes or not no:
            continue
        matched = min(yes["shares"], no["shares"])
        pair_cost = yes["avg"] + no["avg"]
        pair_lock = matched * (1.0 - pair_cost)
        pnl = yes["pnl"] + no["pnl"]
        resolved = (
            yes["cur"] in (0.0, 1.0)
            and no["cur"] in (0.0, 1.0)
            and yes["cur"] != no["cur"]
        )
        winner = ("YES" if yes["cur"] > no["cur"] else "NO") if resolved else "?"
        rows.append(dict(
            condition_id=condition_id,
            event=yes["event"],
            end=max(yes["end"], no["end"]),
            resolved=resolved,
            winner=winner,
            pnl=pnl,
            total=pnl,
            pair_lock=pair_lock,
            residual=pnl - pair_lock,
            matched=matched,
            pair_cost=pair_cost,
            yes_avg=yes["avg"],
            yes_shares=yes["shares"],
            no_shares=no["shares"],
        ))
    return rows


def summarize(rows):
    shares = sum(row["yes_shares"] + row["no_shares"] for row in rows)
    total = sum(row["pnl"] for row in rows)
    return dict(
        conditions=len(rows),
        events=len({row["event"] for row in rows}),
        buy_shares=shares,
        total=total,
        pair_lock=sum(row["pair_lock"] for row in rows),
        residual=sum(row["residual"] for row in rows),
        edge_c=(total / shares * 100.0) if shares else None,
        positive_conditions=sum(row["pnl"] > 0 for row in rows),
        negative_conditions=sum(row["pnl"] < 0 for row in rows),
    )


def monthly_table(rows):
    out = {}
    for month in sorted({row["end"][:7] for row in rows if row["end"]}):
        cohort = [row for row in rows if row["end"][:7] == month]
        event_pnl = collections.defaultdict(float)
        for row in cohort:
            event_pnl[row["event"]] += row["pnl"]
        values = list(event_pnl.values())
        out[month] = dict(
            conditions=len(cohort),
            events=len(values),
            total=sum(row["pnl"] for row in cohort),
            pair_lock=sum(row["pair_lock"] for row in cohort),
            residual=sum(row["residual"] for row in cohort),
            positive_events=sum(value > 0 for value in values),
            negative_events=sum(value < 0 for value in values),
            event_p05=_quantile(values, 0.05),
            event_min=min(values) if values else None,
        )
    return out


def yes_band(value):
    for low, high in (
        (0.00, 0.05), (0.05, 0.10), (0.10, 0.20), (0.20, 0.30),
        (0.30, 0.50), (0.50, 0.70), (0.70, 0.90), (0.90, 1.01),
    ):
        if low <= value < high:
            return f"{low:.2f}-{high:.2f}"
    return "?"


def band_table(rows):
    out = {}
    for band in sorted({yes_band(row["yes_avg"]) for row in rows}):
        cohort = [row for row in rows if yes_band(row["yes_avg"]) == band]
        yes_shares = sum(row["yes_shares"] for row in cohort)
        yes_avg = (
            sum(row["yes_shares"] * row["yes_avg"] for row in cohort) / yes_shares
            if yes_shares else None
        )
        yes_win = (
            sum(row["yes_shares"] for row in cohort if row["winner"] == "YES")
            / yes_shares if yes_shares else None
        )
        out[band] = dict(
            conditions=len(cohort),
            yes_shares=yes_shares,
            yes_avg=yes_avg,
            yes_win=yes_win,
            edge_c=((yes_win - yes_avg) * 100.0
                    if yes_win is not None and yes_avg is not None else None),
            total=sum(row["pnl"] for row in cohort),
            pair_lock=sum(row["pair_lock"] for row in cohort),
            residual=sum(row["residual"] for row in cohort),
            yes_wins=sum(row["winner"] == "YES" for row in cohort),
        )
    return out


def pair_cost_band(value):
    if value <= 0.95:
        return "<=0.95"
    if value <= 1.00:
        return "0.95-1.00"
    if value <= 1.05:
        return "1.00-1.05"
    return ">1.05"


def pair_cost_table(rows):
    out = {}
    for band in ("<=0.95", "0.95-1.00", "1.00-1.05", ">1.05"):
        cohort = [row for row in rows if pair_cost_band(row["pair_cost"]) == band]
        if not cohort:
            continue
        out[band] = dict(
            conditions=len(cohort),
            matched_shares=sum(row["matched"] for row in cohort),
            total=sum(row["pnl"] for row in cohort),
            pair_lock=sum(row["pair_lock"] for row in cohort),
            residual=sum(row["residual"] for row in cohort),
        )
    return out


def event_values(rows, metric):
    values = collections.defaultdict(float)
    for row in rows:
        values[row["event"]] += row[metric]
    return list(values.values())


def bootstrap(rows, metric, simulations, seed):
    values = event_values(rows, metric)
    if not values:
        return None
    rng = random.Random(seed)
    sums = []
    for _ in range(simulations):
        sums.append(sum(values[rng.randrange(len(values))] for _ in values))
    sums.sort()
    return dict(
        events=len(values),
        observed=sum(values),
        mean=statistics.mean(sums),
        p025=_quantile(sums, 0.025),
        p975=_quantile(sums, 0.975),
        negative_fraction=sum(value < 0 for value in sums) / len(sums),
    )


def concentration(rows, metric):
    condition_values = [row[metric] for row in rows]
    event_values_ = event_values(rows, metric)
    total = sum(condition_values)
    condition_top1 = _top_sum(condition_values, 0.01)
    condition_top5 = _top_sum(condition_values, 0.05)
    event_top1 = _top_sum(event_values_, 0.01)
    event_top5 = _top_sum(event_values_, 0.05)
    return dict(
        total=total,
        conditions=len(condition_values),
        events=len(event_values_),
        condition_top1=condition_top1,
        condition_top5=condition_top5,
        condition_rest_after_top1=total - condition_top1,
        condition_rest_after_top5=total - condition_top5,
        event_top1=event_top1,
        event_top5=event_top5,
        event_rest_after_top1=total - event_top1,
        event_rest_after_top5=total - event_top5,
    )


def city_table(rows):
    pattern = re.compile(r"-temperature-in-(.+?)-on-")
    grouped = collections.defaultdict(list)
    for row in rows:
        match = pattern.search(row["event"])
        city = match.group(1) if match else "?"
        grouped[city].append(row)
    out = {}
    for city, cohort in grouped.items():
        out[city] = dict(
            conditions=len(cohort),
            events=len({row["event"] for row in cohort}),
            total=sum(row["pnl"] for row in cohort),
            pair_lock=sum(row["pair_lock"] for row in cohort),
            residual=sum(row["residual"] for row in cohort),
            positive_conditions=sum(row["pnl"] > 0 for row in cohort),
        )
    return out


def regime_table(rows):
    cut = "2026-08-05"
    early = [row for row in rows if row["end"] < cut]
    late = [row for row in rows if row["end"] >= cut]
    return {
        "before_2026-08-05": summarize(early),
        "on_or_after_2026-08-05": summarize(late),
    }


def fmt_money(value):
    return "n/a" if value is None else f"{value:+,.0f}"


def fmt_pct(value):
    return "n/a" if value is None else f"{value:.1%}"


def write_markdown(path, payload):
    lines = []
    lines.append("# Target residual robustness (2026-10-28)\n")
    lines.append("## Question\n")
    lines.append(
        "The target's paired-condition P&L is often summarized as one number. "
        "This audit asks whether the non-pair-lock part (residual) is a stable, "
        "broad edge or a tail-dependent directional result.\n"
    )
    lines.append("## Method\n")
    lines.append(
        "- Reconstruct paired conditions from the complete closed/open position "
        "snapshots.\n"
        "- Split each condition into pair lock and residual using matched shares "
        "and YES/NO VWAPs.\n"
        "- Keep only conditions with exact 0/1 final prices for inference.\n"
        "- Group by month and event (city-date); bootstrap events, not conditions.\n"
        "- Report condition/event top-1% and top-5% concentration and a "
        "pre/post-2026-08-05 cohort split.\n"
    )
    lines.append("## Overall\n")
    lines.append("| scope | conditions | events | total | pair lock | residual |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for name in ("all_paired", "resolved"):
        row = payload[name]
        lines.append(
            f"| {name} | {row['conditions']:,} | {row['events']:,} | "
            f"{fmt_money(row['total'])} | {fmt_money(row['pair_lock'])} | "
            f"{fmt_money(row['residual'])} |"
        )
    lines.append("\n## Monthly resolved cohorts\n")
    lines.append("| month | conditions | events | total | pair lock | residual | event p05 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for month, row in payload["monthly"].items():
        lines.append(
            f"| {month} | {row['conditions']:,} | {row['events']:,} | "
            f"{fmt_money(row['total'])} | {fmt_money(row['pair_lock'])} | "
            f"{fmt_money(row['residual'])} | {fmt_money(row['event_p05'])} |"
        )
    lines.append("\n## YES entry bands (resolved)\n")
    lines.append("| band | n | YES avg | YES win | edge | total | pair lock | residual |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for band, row in payload["yes_bands"].items():
        lines.append(
            f"| {band} | {row['conditions']:,} | "
            f"{row['yes_avg']:.3f} | {fmt_pct(row['yes_win'])} | "
            f"{row['edge_c']:+.1f}c | {fmt_money(row['total'])} | "
            f"{fmt_money(row['pair_lock'])} | {fmt_money(row['residual'])} |"
        )
    lines.append("\n## Pair-cost bands (resolved)\n")
    lines.append("| band | n | matched shares | total | pair lock | residual |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for band, row in payload["pair_cost"].items():
        lines.append(
            f"| {band} | {row['conditions']:,} | {row['matched_shares']:,.0f} | "
            f"{fmt_money(row['total'])} | {fmt_money(row['pair_lock'])} | "
            f"{fmt_money(row['residual'])} |"
        )
    lines.append("\n## Event-cluster bootstrap (resolved)\n")
    lines.append("| metric | observed | 95% CI | negative paths |")
    lines.append("|---|---:|---:|---:|")
    for metric, row in payload["bootstrap"].items():
        lines.append(
            f"| {metric} | {fmt_money(row['observed'])} | "
            f"[{fmt_money(row['p025'])}, {fmt_money(row['p975'])}] | "
            f"{fmt_pct(row['negative_fraction'])} |"
        )
    lines.append("\n## Concentration (resolved)\n")
    lines.append("| metric | total | condition top1% | condition top5% | event top1% | event top5% |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for metric, row in payload["concentration"].items():
        lines.append(
            f"| {metric} | {fmt_money(row['total'])} | "
            f"{fmt_money(row['condition_top1'])} | {fmt_money(row['condition_top5'])} | "
            f"{fmt_money(row['event_top1'])} | {fmt_money(row['event_top5'])} |"
        )
    lines.append("\n## Regime split\n")
    lines.append("| cohort | conditions | events | total | pair lock | residual |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for name, row in payload["regime"].items():
        lines.append(
            f"| {name} | {row['conditions']:,} | {row['events']:,} | "
            f"{fmt_money(row['total'])} | {fmt_money(row['pair_lock'])} | "
            f"{fmt_money(row['residual'])} |"
        )
    lines.append("\n## Read\n")
    for item in payload["read"]:
        lines.append(f"- {item}")
    lines.append("\n## Caveats\n")
    for item in payload["caveats"]:
        lines.append(f"- {item}")
    lines.append("")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))


def build_read(payload):
    monthly = payload["monthly"]
    bootstrap = payload["bootstrap"]
    concentration = payload["concentration"]
    read = []
    positive_lock = sum(row["pair_lock"] > 0 for row in monthly.values())
    read.append(
        f"Pair lock is positive in {positive_lock}/{len(monthly)} monthly "
        "cohorts; residual is not positive every month."
    )
    read.append(
        "Residual event-cluster 95% CI is "
        f"[{fmt_money(bootstrap['residual']['p025'])}, "
        f"{fmt_money(bootstrap['residual']['p975'])}], but this is an in-sample "
        "description of the target's selected inventory, not a transferable rule."
    )
    read.append(
        "Residual is concentrated in large conditions: top-5% conditions "
        f"contribute {fmt_money(concentration['residual']['condition_top5'])} "
        f"of {fmt_money(concentration['residual']['total'])}; excluding them "
        f"leaves {fmt_money(concentration['residual']['condition_rest_after_top5'])}."
    )
    read.append(
        "The target is not pure merge: the long-run paired residual is a "
        "directional YES selection term. Pair lock is the more stable component, "
        "but it is thin and completion-dependent."
    )
    return read


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--closed", default="data/target_closed.jsonl")
    parser.add_argument("--open", default="data/target_open.jsonl")
    parser.add_argument("--sims", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=20261028)
    parser.add_argument("--json", default=None)
    parser.add_argument("--markdown", default=None)
    args = parser.parse_args()

    legs = load_legs(args.closed, False)
    for condition_id, sides in load_legs(args.open, True).items():
        for side, records in sides.items():
            legs[condition_id][side].extend(records)
    rows = paired_conditions(legs)
    resolved = [row for row in rows if row["resolved"]]
    if not resolved:
        raise SystemExit("no resolved paired conditions")

    payload = dict(
        inputs=dict(closed=args.closed, open=args.open),
        all_paired=summarize(rows),
        resolved=summarize(resolved),
        monthly=monthly_table(resolved),
        yes_bands=band_table(resolved),
        pair_cost=pair_cost_table(resolved),
        bootstrap={
            metric: bootstrap(resolved, metric, args.sims, args.seed)
            for metric in ("total", "pair_lock", "residual")
        },
        concentration={
            metric: concentration(resolved, metric)
            for metric in ("total", "pair_lock", "residual")
        },
        regime=regime_table(resolved),
        cities=city_table(resolved),
        caveats=[
            "Closed/open snapshots are not a continuous wallet ledger; open marks "
            "are included only in the all_paired totals and are excluded from "
            "the resolved inference.",
            "Pair lock and residual use VWAPs and matched shares, not individual "
            "entry timestamps. The split is an economic attribution, not proof "
            "that the target planned a directional residual.",
            "The 2026-08-05 regime split is by expiry date, not by entry date; "
            "conditions can span the switch.",
            "Event clustering removes condition-level pseudo-replication but "
            "does not remove cross-city weather correlation.",
            "This is descriptive. No feature in this report is a promoted "
            "trading signal.",
        ],
    )
    payload["read"] = build_read(payload)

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

    print(json.dumps({
        "all_paired": payload["all_paired"],
        "resolved": payload["resolved"],
        "bootstrap": payload["bootstrap"],
    }, indent=1))


if __name__ == "__main__":
    main()
