"""Run Mini twice and reconcile the native account tables."""

import json
import os
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from math import isclose
from pathlib import Path

import yaml
from joseph_mini.batch_results import read_results
from lesson import config, load_input, run
from turtle_scenario import MODE, PRODUCT, SYMBOL, TERMS, inputs, replay_days, venue


def require(condition, message):
    if not condition:
        raise ValueError(message)


def effective_config():
    doc = yaml.safe_load(Path("batch.yaml").read_text())
    require(doc["accounts"][0]["initial_capital"] == config()["capital"], "capital mismatch")
    if MODE in ("lake_signals", "lake_close"):
        require(os.environ.get("TURTLE_INPUT_ADAPTER"), "independent input adapter required")
        days = replay_days()
        doc.update(start=days[0], end=days[-1])
        doc["strategies"][0]["params"].update(
            signal_source=MODE, receipt=os.environ["TURTLE_PIN_MANIFEST_SHA256"]
        )
    if MODE == "lake_close":
        doc["dal"].pop("cache_dir")
        doc["dal"]["memory_future_bars"] = True
        doc["dal"]["providers"] = {"lesson_daily": {"cache": False}}
        doc["dal"]["sources"]["future-bar"] = ["lesson_daily"]
        doc["close_confirmation_cutoffs"] = {d: d + "T17:00:00+08:00" for d in days}
        doc["trading_gateway"]["params"]["post_close_time"] = "17:00"
    require(
        [doc["start"], doc["end"]] == [replay_days()[0], replay_days()[-1]],
        "window mismatch",
    )
    return doc


def invoke(path, *args):
    # Same entry point as the installed joseph CLI. The working directory contains
    # the lesson plugin. Neither process injects project source paths.
    command = [
        sys.executable,
        "-B",
        "-c",
        "import sys; from joseph_mini.batch_cli import main; sys.exit(main(sys.argv[1:]))",
        "batch",
        "--no-progress",
        "--path-config",
        str(path),
        *args,
    ]
    result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=180)
    if result.returncode:
        diagnostic = next(
            (
                line
                for line in reversed(result.stderr.splitlines())
                if line.startswith("joseph batch:")
            ),
            "see local Batch diagnostics",
        )
        raise RuntimeError(f"Batch {args[0]} failed. {diagnostic}")
    return result.stdout


def replay(path, directory):
    invoke(path, "--dir-output", str(directory))
    tables = read_results(directory).instances["breakout"].tables
    return {k: v.to_pylist() for k, v in tables.items()}


def input_receipts(manifest, doc):
    """Keep only revision metadata for the four admitted roles."""
    (instance,) = manifest["instances"]
    sources = doc["dal"]["sources"]
    receipts = {}
    for item in instance["provenance"]:
        role = item["capability"]
        require(
            role in sources and role not in receipts and [item["provider"]] == sources[role],
            "unexpected provider",
        )
        memory = role == "future-bar"
        require(
            item["cache"]["effective"] is not memory and (item.get("mode") == "memory") == memory,
            "unexpected storage policy",
        )
        (revision,) = item["revisions"]
        require(revision["revision_id"] and revision["content_digest"], "missing input digest")
        receipts[role] = {
            "provider": item["provider"],
            "revision": revision["revision_id"],
            "content": revision["content_digest"],
            "cells": len(revision["scope"]),
            "memory": memory,
        }
    require(receipts.keys() == sources.keys(), "missing input role")
    return receipts


def memory_run(doc):
    from joseph_mini.batch import run_batch
    from joseph_mini.batch_config import BatchConfig

    require(
        "close_confirmation_cutoffs" in BatchConfig.model_fields,
        "install the Mini build with post-close confirmation support",
    )
    with tempfile.TemporaryDirectory(prefix="lesson-") as folder:
        cfg = BatchConfig.model_validate(doc)
        result = run_batch(cfg, base_dir=Path(folder))
        receipts = input_receipts(result.manifest, doc)
        return {k: v.to_pylist() for k, v in result.instances["breakout"].tables.items()}, receipts


def prepare_and_run(doc):
    require(doc == effective_config(), "configuration changed")
    if MODE == "lake_close":
        from turtle_scenario import execution_inputs

        tables, receipts = memory_run(doc)
        execution_inputs.cache_clear()
        inputs.cache_clear()
        require(doc == effective_config(), "reloaded configuration changed")
        repeated, second_receipts = memory_run(doc)
        require(receipts == second_receipts, "input revisions changed on repeat")
        require(tables == repeated, "account tables changed on repeat")
        return {
            "status": "replayed",
            "receipts": receipts,
            "read_policy": "in-process",
            "stages": [{"stage": "admission and replay", "runs": 2, "tables": len(tables)}],
        }, tables
    with tempfile.TemporaryDirectory(prefix="turtle-") as folder:
        root = Path(folder)
        path = root / "batch.yaml"
        path.write_text(yaml.safe_dump(doc))
        prepared = json.loads(invoke(path, "--prepare-only"))
        require(
            prepared["status"] == "prepared"
            and not prepared["deferred"]
            and all(s["status"] == "completed" for s in prepared["stages"]),
            "incomplete preparation",
        )
        tables = replay(path, root / "first")
        second = replay(path, root / "repeat")
        require(tables == second, "account tables changed on repeat")
    return prepared, tables


def reference_check(tables):
    """Run the independent control only after Batch has finished."""
    settings = config()
    rows, sessions, label = load_input(settings["symbol"])
    require((label == "synthetic") == (MODE == "synthetic"), "reference mode mismatch")
    require((rows, sessions) == inputs(), "input mismatch")
    if MODE == "lake_close":
        originals = {row["date"]: row["close"] for row in rows}
        for fill in tables["fills"]:
            require(
                fill["symbol"] == SYMBOL
                and fill["fill_price"] == originals[str(fill["trading_date"])],
                "fill differs from independent reading",
            )
    control = run(rows, sessions, settings)
    attempts = Counter(event["date"] for event in control.trace)
    accepted = defaultdict(list)
    for event in control.trace:
        if event["accepted"]:
            accepted[event["date"]].append(event)
    targets = {}
    position = 0
    prices = venue()
    for day in sessions:
        for event in accepted[day]:
            position = event["position"]
        targets[day] = position
    decision_days = replay_days()
    require(
        [str(x["trading_date"]) for x in tables["decisions"]] == decision_days,
        "missing decision",
    )
    aligned = decision_days if MODE == "lake_close" else sessions[: len(decision_days)]
    for i, record in enumerate(tables["decisions"]):
        payload = json.loads(record["payload"])
        signal_day = aligned[i]
        require(
            payload
            == {
                "signal_day": signal_day,
                "reference_contracts": targets[signal_day],
                "attempts": attempts[signal_day],
            },
            f"reference mismatch at {i}",
        )
        px = prices[decision_days[i]]["close"]
        weight = targets[signal_day] * px * settings["contract"]["size"] / settings["capital"]
        require(isclose(record["weight"], weight, abs_tol=1e-12), "weight mismatch")
    last = aligned[-1]
    allocations = {x["decision_id"]: x for x in tables["allocations"]}
    changes = []
    for i, record in enumerate(tables["decisions"]):
        leg = allocations[record["decision_id"]]
        ref = targets[aligned[i]]
        if leg["admitted_quantity"] != ref:
            changes.append(
                {
                    "day": str(record["trading_date"]),
                    "reference": ref,
                    "funded": leg["admitted_quantity"],
                }
            )
    return {
        "input_sessions": len(sessions),
        "funded_size_differences": len(changes),
        "first_size_difference": changes[0] if changes else None,
        "matched_decisions": len(decision_days),
        "full_reference_attempts": len(control.trace),
        "eligible_attempts": sum(n for d, n in attempts.items() if d <= last),
        "eligible_acceptances": sum(len(v) for d, v in accepted.items() if d <= last),
        "outside_decision_window": sum(n for d, n in attempts.items() if d > last),
    }


def check_zero_fill(order, legs, target, capacity):
    """A reversal must close the old side before the new side can use any volume."""
    require(
        order["placed_at"] is None and order["average_fill_price"] is None,
        "unexpected placement or price on zero fill",
    )
    closing = [leg for leg in legs if leg["offset"] in {"CLOSE", "CLOSE_YESTERDAY"}]
    opening = [leg for leg in legs if leg["offset"] == "OPEN"]
    require(
        len(closing) + len(opening) == len(legs) and len(closing) <= 1 and len(opening) <= 1,
        "invalid daily order legs",
    )
    direction = 1 if order["side"] == "BUY" else -1
    if closing and opening:
        close, entry = closing[0], opening[0]
        require(
            close["side"] == entry["side"]
            and close["trading_date"] == entry["trading_date"]
            and target == direction * entry["quantity"],
            "invalid reversal legs",
        )
        if order["offset"] == "OPEN":
            if close["filled_quantity"] < close["quantity"]:
                require(order["reason"] == "dependency unfilled", "unfinished reversal close")
                return
            capacity -= close["filled_quantity"]
    elif closing:
        require(direction * target <= 0, "invalid closing offset")
    else:
        require(direction * target >= order["quantity"], "invalid opening offset")
    require(
        order["reason"] == "no fill at the bar" and capacity == 0,
        "zero fill without exhausted capacity",
    )


def check_fills(tables, days, prices, participation):
    total = Counter()
    require(0 < participation <= 1, "invalid participation")

    def capacity(day):
        volume = prices[str(day)]["volume"] if MODE == "lake_close" else TERMS["volume"]
        return int(Decimal(str(volume)) * Decimal(str(participation)))

    decisions = {r["decision_id"]: r for r in tables["decisions"]}
    orders = {r["order_id"]: r for r in tables["orders"]}
    require(
        len(decisions) == len(tables["decisions"]) == len(days)
        and len(orders) == len(tables["orders"]),
        "duplicate id",
    )
    allocations = {r["decision_id"]: r for r in tables["allocations"]}
    require(
        len(allocations) == len(tables["allocations"]) and allocations.keys() == decisions.keys(),
        "missing or duplicate allocation",
    )
    for key, leg in allocations.items():
        require(leg["trading_date"] == decisions[key]["trading_date"], "allocation date")
    calendar = {day: i for i, day in enumerate(days)}
    filled = Counter()
    fill_ids = set()
    clock = "T17:00:00" if MODE == "lake_close" else "T15:00:00"
    require({r["trading_date"] for r in decisions.values()} == set(days), "decision calendar")
    for record in decisions.values():
        require(
            record["timestamp"] == str(record["trading_date"]) + clock,
            "unexpected daily decision time",
        )
    legs = defaultdict(list)
    for order in orders.values():
        require(order["decision_id"] in decisions, "orphan order")
        decision = decisions[order["decision_id"]]
        legs[order["decision_id"]].append(order)
        stamp = str(decision["trading_date"]) + clock
        require(
            order["submitted_at"] == decision["timestamp"] == stamp
            and decision["symbol"] == PRODUCT
            and order["symbol"] == SYMBOL
            and order["side"] in {"BUY", "SELL"}
            and order["quantity"] > 0
            and order["quantity"] == int(order["quantity"]),
            "order linkage",
        )
    for f in tables["fills"]:
        require(
            f["fill_id"] not in fill_ids and f["order_id"] in orders,
            "duplicate or orphan fill",
        )
        fill_ids.add(f["fill_id"])
        order = orders[f["order_id"]]
        decision = decisions[order["decision_id"]]
        index = calendar[decision["trading_date"]]
        day = f["trading_date"]
        require(
            index + 1 < len(days) and days[index + 1] == day == order["trading_date"],
            "fill outside next session",
        )
        require(
            f["timestamp"]
            == f["filled_at"]
            == order["filled_at"]
            == order["placed_at"]
            == str(day) + clock,
            "wrong fill cutoff",
        )
        require(
            all(f[k] == order[k] for k in ("submitted_at", "symbol", "side", "offset")),
            "fill linkage",
        )
        require(
            f["fill_price"] == prices[str(day)]["close"]
            and isclose(order["average_fill_price"], f["fill_price"], rel_tol=0, abs_tol=1e-9),
            "wrong close",
        )
        if MODE == "lake_close":
            bar = prices[str(day)]
            require(
                bar["known_at"] == f["filled_at"] + "+08:00"
                and order["submitted_at"] < str(day) + "T15:00:00" < f["filled_at"],
                "confirmation chronology",
            )
        quantity = f["fill_quantity"]
        require(quantity > 0 and quantity == int(quantity), "invalid lot")
        total[day] += quantity
        require(total[day] <= capacity(day), "session participation exceeded")
        filled[f["order_id"]] += quantity
    for oid, order in orders.items():
        require(
            filled[oid] == order["filled_quantity"] <= order["quantity"],
            "unreconciled order",
        )
        if not filled[oid]:
            require(order["filled_at"] is None, "unfilled order has a fill time")
        if order["status"] == "FILLED":
            require(
                filled[oid] == order["quantity"] and order["reason"] is None, "invalid fill status"
            )
            continue
        key = order["decision_id"]
        index = calendar[decisions[key]["trading_date"]]
        require(
            order["status"] == "CANCELLED" and filled[oid] < order["quantity"],
            "invalid cancellation",
        )
        if index == len(days) - 1:
            require(
                order["reason"] == "window end" and not filled[oid], "unexpected unfilled order"
            )
            continue
        day = days[index + 1]
        require(order["trading_date"] == day, "cancellation outside next session")
        if not filled[oid]:
            check_zero_fill(order, legs[key], allocations[key]["admitted_quantity"], capacity(day))
        else:
            require(
                order["reason"] == "participation"
                and total[day] == capacity(day)
                and order["placed_at"] == str(day) + clock,
                "invalid capacity cancellation",
            )
    require(fill_ids, "no fills to verify")


def reconcile(tables, *, participation=None):
    settings = config()
    days = list(map(date.fromisoformat, replay_days()))
    prices = venue()
    if participation is None:
        participation = effective_config()["trading_gateway"]["params"]["participation"]
    check_fills(tables, days, prices, participation)
    daily = tables["daily"]
    require([r["trading_date"] for r in daily] == days, "daily calendar mismatch")
    fees = Counter()
    fills = Counter()
    margins = Counter()
    signed = Counter()
    changes = Counter()
    closed = Counter()
    opened = Counter()
    flows = Counter()
    contract = settings["contract"]
    size = contract["size"]
    for f in tables["fills"]:
        day = f["trading_date"]
        fees[day] += f["fee"]
        fills[day] += 1
        require(f["side"] in {"BUY", "SELL"}, "invalid fill side")
        require(f["offset"] in {"OPEN", "CLOSE", "CLOSE_YESTERDAY"}, "invalid daily offset")
        quantity = f["fill_quantity"] * (1 if f["side"] == "BUY" else -1)
        changes[day] += quantity
        lots = opened if f["offset"] == "OPEN" else closed
        lots[day, f["side"]] += abs(quantity)
        require(
            abs(f["fee"] - f["fill_quantity"] * f["fill_price"] * size * contract["variable"])
            <= 0.005001,
            "fee mismatch",
        )
    for pos in tables["positions"]:
        day = pos["trading_date"]
        require(day in days and pos["symbol"] == SYMBOL, "unknown position")
        signed[day] += pos["quantity"] * (1 if pos["direction"] == "LONG" else -1)
        margins[day] += pos["margin"]
        expected = (
            pos["quantity"]
            * prices[str(day)]["settle" if MODE == "lake_close" else "close"]
            * size
            * TERMS["margin"]
        )
        require(abs(pos["margin"] - expected) < 0.01, "position margin mismatch")
    for entry in tables["ledger"]:
        require(entry["trading_date"] in days, "off-calendar ledger")
        flows[entry["trading_date"]] += entry["amount"]
    require(
        tables["ledger"][0]["entry_type"] == "INIT"
        and tables["ledger"][0]["amount"] == settings["capital"],
        "initial capital",
    )
    # The signed position at a decision plus its net orders must reach Mini's
    # admitted target in this unconstrained demonstration.
    pending = Counter()
    for order in tables["orders"]:
        pending[order["decision_id"]] += order["quantity"] * (1 if order["side"] == "BUY" else -1)
    for leg in tables["allocations"]:
        require(
            signed[leg["trading_date"]] + pending[leg["decision_id"]] == leg["admitted_quantity"],
            "allocation mismatch",
        )
    prior_mark = 0.0
    for index, row in enumerate(daily):
        day = days[index]
        prior = days[index - 1] if index else None
        require(signed[day] == signed[prior] + changes[day], "position mismatch")
        require(
            row["fill_count"] == fills[day] and abs(row["fees"] - fees[day]) < 0.01,
            "daily fees or fills",
        )
        require(abs(row["account_margin"] - margins[day]) < 0.01, "margin mismatch")
        # One net position, one execution price. Closed lots realize P&L
        # separately. Only surviving lots and new lots are marked at settlement.
        price = prices[str(day)]
        mark = price["settle" if MODE == "lake_close" else "close"]
        held = signed[day]
        old = signed[prior]
        carried = (1 if held > 0 else -1) * min(abs(old), abs(held)) if old * held > 0 else 0
        # A reversal closes the old side before opening the new one.
        for side, direction in (("BUY", 1), ("SELL", -1)):
            require(
                closed[day, side] == max(0, direction * (carried - old))
                and opened[day, side] == max(0, direction * (held - carried)),
                "fill offset inconsistent with position",
            )
        expected_mark = size * (
            carried * (mark - prior_mark) + (held - carried) * (mark - price["close"])
        )
        require(abs(row["settlement_pnl"] - expected_mark) < 0.01, "daily settlement mismatch")
        # Independently include realized P&L on closed lots. All fills use one close.
        gross = size * (old * (price["close"] - prior_mark) + held * (mark - price["close"]))
        opening = daily[index - 1]["equity"] if index else settings["capital"]
        require(abs(row["equity"] - opening - gross + fees[day]) < 0.01, "equity change mismatch")
        prior_mark = mark
        previous = daily[index - 1]["equity"] if index else 0
        require(abs(row["equity"] - previous - flows[day]) < 0.01, "ledger mismatch")
    first = tables["fills"][0]
    order = next(r for r in tables["orders"] if r["order_id"] == first["order_id"])
    decision = next(r for r in tables["decisions"] if r["decision_id"] == order["decision_id"])
    return {
        "execution": "historical close, simulated fill"
        if MODE == "lake_close"
        else "synthetic next_close",
        "first_signal_session": json.loads(decision["payload"])["signal_day"],
        "first_decision": decision["timestamp"],
        "first_fill": first["filled_at"],
        "orders": len(tables["orders"]),
        "fills": len(tables["fills"]),
        "fees": round(sum(fees.values()), 2),
        "peak_margin": round(max(r["account_margin"] for r in daily), 2),
        "ending_equity": round(daily[-1]["equity"], 2),
    }


WINDOWS = {
    "july": ("2022-07-01", "2022-07-29", 21),
    "full": ("2022-01-24", "2022-09-16", 158),
}


def lake_preflight(window):
    """Check pinned inputs only. Never submit a partial source map to Batch."""
    from importlib.metadata import version
    from importlib.util import find_spec

    from joseph_dal import CoverageCell
    from lake_compare import plugin_input
    from turtle_batch import DAILY, DailySchedule

    start, end, count = WINDOWS[window]
    doc = yaml.safe_load(Path("batch.yaml").read_text())
    strategy = doc["strategies"][0]
    gateway = doc["trading_gateway"]["params"]
    plan = DailySchedule()
    require(
        strategy["klass"] == "DailyTurtle"
        and strategy["params"]["primary_instrument"] == SYMBOL
        and plan.products == (PRODUCT,)
        and plan.clock == DAILY
        and plan.warmup_sessions == 1
        and gateway["bar_class"] == "daily"
        and gateway["fill_timing"] == plan.decision_timing == "next_close",
        "expected fixed daily contract and next_close",
    )
    coverage, days = plugin_input(window=(start, end))
    require(
        coverage["symbol"] == SYMBOL
        and coverage["bars"] == coverage["catalog_rows"] == len(days) == count
        and days == sorted(set(days))
        and days[0] == start
        and days[-1] == end,
        "wrong contract or incomplete input window",
    )
    warmup, *sessions = map(date.fromisoformat, days)
    plan.plan_window(sessions, [warmup], days[1:])
    demands = plan.demands(sessions[0], sessions[-1])
    require(demands == [CoverageCell(DAILY, d, SYMBOL) for d in sessions], "wrong physical demand")
    # The accepted CSV has exactly three capabilities. It cannot attest execution terms.
    gaps = [
        (
            f"execution-terms: no verified {SYMBOL} {start}..{end} "
            f"{doc['accounts'][0]['margin_class']} long/short fees and margins available by decision time"
        )
    ]
    gaps.append("future-bar: assumed 17:00 publication cannot support a strict 15:00 close")
    if find_spec("joseph_dal_lake") is None:
        gaps.append("joseph_dal_lake unavailable in Batch interpreter")
    for role in ("catalog", "calendar"):
        if coverage[role + "_unavailable_at_close"]:
            gaps.append(f"{role}: historical visibility by 15:00 unverified")
    return {
        "gateway_post_close_time": gateway["post_close_time"],
        "margin_class": doc["accounts"][0]["margin_class"],
        "input_coverage": "complete",
        "manifest_sha256": os.environ["TURTLE_PIN_MANIFEST_SHA256"],
        "mini": version("joseph-mini"),
        "dal": version("joseph-dal"),
        **coverage,
        "product": PRODUCT,
        "fill_timing": gateway["fill_timing"],
        "framework_warmup": days[0],
        "start": days[1],
        "end": days[-1],
        "physical_strategy_demands": len(demands),
        "indicator_warmup": config()["warmup"],
        "strict_execution": "blocked",
        "gaps": gaps,
        "batch_preparation": "not run",
        "framework_demands": None,
        "deferred": None,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Fixed-contract Lake input coverage only")
    parser.add_argument("--lake-preflight", required=True, choices=("july", "full"))
    args = parser.parse_args()
    try:
        report = lake_preflight(args.lake_preflight)
    except subprocess.CalledProcessError:
        raise SystemExit(
            "Lake input check failed. Check pins, scope, session coverage and clocks."
        ) from None
    print(json.dumps(report, indent=2, sort_keys=True))
    if report["strict_execution"] == "blocked":
        raise SystemExit(2)
