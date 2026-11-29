#!/usr/bin/env python3
"""Select the frozen target-taker branch for the d40 execution experiment.

This is a thin, deterministic selector for the already frozen Phase-2 rule:
target-owned taker, BUY YES, target VWAP < 0.30, and no prior target maker in
the same condition within one hour.  It neither reads settlement nor tunes the
rule.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable

VWAP_MAX = 0.30
PRIOR_MAKER_SECONDS = 3600.0


def load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _token(value: Any) -> str:
    text = str(value or "")
    if text.startswith("0x"):
        return str(int(text, 16))
    return text


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def token_leg_map(activity_rows: Iterable[dict[str, Any]]) -> tuple[dict[str, str], dict[str, str]]:
    """Map public TRADE asset ids to YES/NO and condition ids.

    Conflicting observations are a hard error: silently choosing one would make
    the signal selector non-deterministic.
    """
    legs: dict[str, str] = {}
    conditions: dict[str, str] = {}
    for row in activity_rows:
        if str(row.get("type") or "").upper() != "TRADE":
            continue
        token = _token(row.get("asset"))
        leg = str(row.get("outcome") or "").strip().lower()
        condition = str(row.get("conditionId") or "").strip().lower()
        if not token or leg not in {"yes", "no"}:
            continue
        previous = legs.get(token)
        if previous is not None and previous != leg:
            raise ValueError(f"token leg conflict: {token}")
        old_condition = conditions.get(token)
        if old_condition is not None and condition and old_condition != condition:
            raise ValueError(f"token condition conflict: {token}")
        legs[token] = leg
        if condition:
            conditions[token] = condition
    return legs, conditions


def _order_condition(order: dict[str, Any], token_conditions: dict[str, str]) -> str:
    return str(order.get("condition") or token_conditions.get(_token(order.get("token"))) or "").lower()


def has_prior_maker(order: dict[str, Any], makers_by_condition: dict[str, list[float]],
                    lookback_seconds: float = PRIOR_MAKER_SECONDS) -> bool:
    """Return whether a maker exists in [signal-lookback, signal)."""
    condition = str(order.get("condition") or "").lower()
    signal_ts = _finite(order.get("first_ts"))
    if not condition or signal_ts is None:
        return False
    start = signal_ts - float(lookback_seconds)
    return any(start <= ts < signal_ts for ts in makers_by_condition.get(condition, ()))


def _compact(order: dict[str, Any], branch: str, leg: str) -> dict[str, Any]:
    return {
        "branch": branch,
        "order_hash": str(order.get("order_hash") or "").lower(),
        "condition": str(order.get("condition") or "").lower(),
        "token": _token(order.get("token")),
        "leg": leg,
        "side": str(order.get("side") or "").lower(),
        "target_vwap": float(order.get("vwap")),
        "target_shares": float(order.get("total_shares") or 0.0),
        "target_cost": float(order.get("total_cost") or 0.0),
        "signal_ts": float(order.get("first_ts") or 0.0),
        "last_fill_ts": float(order.get("last_ts") or 0.0),
        "fill_count": int(order.get("fill_count") or 0),
    }


def select_signals(
    orders: Iterable[dict[str, Any]],
    token_legs: dict[str, str],
    *,
    start_ts: float,
    stop_ts: float,
    vwap_max: float = VWAP_MAX,
    maker_lookback_seconds: float = PRIOR_MAKER_SECONDS,
    token_conditions: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Apply the frozen signal rule and return primary rows."""
    token_conditions = token_conditions or {}
    rows = [dict(row) for row in orders]
    makers: dict[str, list[float]] = collections.defaultdict(list)
    for row in rows:
        if str(row.get("role") or "").lower() != "maker":
            continue
        condition = _order_condition(row, token_conditions)
        ts = _finite(row.get("first_ts"))
        if condition and ts is not None:
            makers[condition].append(ts)
    out = []
    for row in rows:
        condition = _order_condition(row, token_conditions)
        token = _token(row.get("token"))
        leg = token_legs.get(token)
        signal_ts = _finite(row.get("first_ts"))
        vwap = _finite(row.get("vwap"))
        if (
            str(row.get("role") or "").lower() != "taker"
            or str(row.get("side") or "").lower() != "buy"
            or leg != "yes"
            or signal_ts is None
            or not (float(start_ts) <= signal_ts < float(stop_ts))
            or vwap is None
            or vwap >= float(vwap_max)
        ):
            continue
        normalized = dict(row, condition=condition)
        if has_prior_maker(normalized, makers, maker_lookback_seconds):
            continue
        out.append(_compact(normalized, "fresh_cheap_yes_target_taker", leg))
    out.sort(key=lambda row: (row["signal_ts"], row["condition"], row["order_hash"]))
    return out


def all_target_takers(orders: Iterable[dict[str, Any]], token_legs: dict[str, str],
                      token_conditions: dict[str, str], *, start_ts: float,
                      stop_ts: float) -> list[dict[str, Any]]:
    out = []
    for order in orders:
        if str(order.get("role") or "").lower() != "taker":
            continue
        ts = _finite(order.get("first_ts"))
        if ts is None or not (start_ts <= ts < stop_ts):
            continue
        normalized = dict(order, condition=_order_condition(dict(order), token_conditions))
        leg = token_legs.get(_token(order.get("token")), "unknown")
        out.append(_compact(normalized, "all_target_taker", leg))
    out.sort(key=lambda row: (row["signal_ts"], row["condition"], row["order_hash"]))
    return out


def unfiltered_cheap_yes(orders: Iterable[dict[str, Any]], token_legs: dict[str, str],
                        token_conditions: dict[str, str], *, start_ts: float,
                        stop_ts: float) -> list[dict[str, Any]]:
    out = []
    for order in orders:
        if str(order.get("role") or "").lower() != "taker":
            continue
        token = _token(order.get("token"))
        vwap = _finite(order.get("vwap"))
        ts = _finite(order.get("first_ts"))
        if (token_legs.get(token) == "yes" and vwap is not None and vwap < VWAP_MAX
                and ts is not None and start_ts <= ts < stop_ts):
            normalized = dict(order, condition=_order_condition(dict(order), token_conditions))
            out.append(_compact(normalized, "unfiltered_cheap_yes_target_taker", "yes"))
    out.sort(key=lambda row: (row["signal_ts"], row["condition"], row["order_hash"]))
    return out


def _sha(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orders", required=True)
    parser.add_argument("--activity", required=True)
    parser.add_argument("--start-epoch", required=True, type=float)
    parser.add_argument("--stop-epoch", required=True, type=float)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    orders = load_jsonl(args.orders)
    activity = load_jsonl(args.activity)
    token_legs, token_conditions = token_leg_map(activity)
    primary = select_signals(
        orders, token_legs, start_ts=args.start_epoch, stop_ts=args.stop_epoch)
    all_takers = all_target_takers(
        orders, token_legs, token_conditions,
        start_ts=args.start_epoch, stop_ts=args.stop_epoch)
    cheap = unfiltered_cheap_yes(
        orders, token_legs, token_conditions,
        start_ts=args.start_epoch, stop_ts=args.stop_epoch)
    for name, rows in (
        ("SIGNALS.jsonl", primary),
        ("SIGNALS_ALL_TARGET_TAKER.jsonl", all_takers),
        ("SIGNALS_UNFILTERED_CHEAP_YES.jsonl", cheap),
    ):
        (out_dir / name).write_text(
            "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
            encoding="utf-8")
    summary = {
        "schema": "poly_weather.d40_signal_selection_v1",
        "orders": len(orders),
        "activity_rows": len(activity),
        "token_legs": len(token_legs),
        "taker_orders_in_window": len(all_takers),
        "unfiltered_cheap_yes": len(cheap),
        "fresh_cheap_yes_primary": len(primary),
        "primary_conditions": len({row["condition"] for row in primary}),
        "primary_tokens": len({row["token"] for row in primary}),
        "primary_shares": sum(row["target_shares"] for row in primary),
        "primary_price_min": min((row["target_vwap"] for row in primary), default=None),
        "primary_price_max": max((row["target_vwap"] for row in primary), default=None),
        "vwap_max_exclusive": VWAP_MAX,
        "prior_maker_seconds": PRIOR_MAKER_SECONDS,
        "input_hashes": {
            "orders": _sha(args.orders),
            "activity": _sha(args.activity),
        },
    }
    (out_dir / "SIGNAL_SELECTION.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
