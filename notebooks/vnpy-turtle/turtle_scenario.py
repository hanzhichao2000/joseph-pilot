"""Separate a cached teaching venue from in-memory historical observations."""

import os
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from joseph_components import TimedBars
from joseph_dal import CoverageCell
from joseph_dal.memory_batch import admit_memory
from joseph_dal.protocols import CapabilityDeclaration
from lesson import config, synthetic

ZONE = ZoneInfo("Asia/Shanghai")
PRODUCT = "CFFEX.IF"
SYMBOL = "CFFEX.IF2209"
TERMS = yaml.safe_load(Path("scenario.yaml").read_text())
MODE = os.environ.get("TURTLE_05_MODE", "synthetic")


class ResearchBars(TimedBars):
    provider_id = "turtle-research"
    declaration = CapabilityDeclaration(
        capability_id="future-bar",
        schema_version="1",
        source=provider_id,
        history_mode="by_date",
    )


@lru_cache(maxsize=1)
def inputs():
    """Load bars, never signals. Called once per isolated prepare/replay process."""
    if MODE == "synthetic":
        if any(
            os.environ.get(k)
            for k in (
                "TURTLE_PIN_MANIFEST",
                "TURTLE_INPUT_ADAPTER",
                "TURTLE_LAKE_PYTHON",
                "TURTLE_START",
                "TURTLE_END",
                "TURTLE_PIN_MANIFEST_SHA256",
            )
        ):
            raise ValueError("clear private inputs or select a Lake mode explicitly")
        return synthetic(config()["symbol"])
    if MODE not in ("lake_signals", "lake_close"):
        raise ValueError("unknown 05 mode")
    from lake_compare import plugin_input

    if not all(
        os.environ.get(key)
        for key in (
            "TURTLE_LAKE_PYTHON",
            "TURTLE_PIN_MANIFEST",
            "TURTLE_PIN_MANIFEST_SHA256",
            "TURTLE_START",
            "TURTLE_END",
        )
    ):
        raise ValueError("missing pinned Lake inputs")
    if MODE == "lake_close":
        full, days = execution_inputs()
        rows = [
            {k: row[k] for k in ("symbol", "date", "open", "high", "low", "close")} for row in full
        ]
    else:
        rows, days = plugin_input()
    if len(days) < config()["warmup"] + 3:
        raise ValueError("insufficient signal history for a later fill")
    return rows, days


def observed(previous, cutoff):
    """Only a previous-session observation can reach this 15:00 decision."""
    if cutoff.utcoffset() is None or previous >= cutoff.astimezone(ZONE).date():
        raise ValueError("expected an earlier signal session")
    cell = CoverageCell("future-bar", previous, config()["symbol"])
    source = ResearchBars(inputs()[0], cutoff)
    ((stamp, row),) = admit_memory({cell}, source).events()
    if stamp > cutoff:
        raise ValueError("late signal")
    return row


@lru_cache(maxsize=1)
def execution_inputs():
    from lake_compare import plugin_input

    if MODE != "lake_close":
        raise ValueError("historical execution was not selected")
    return plugin_input(execution=True)


def venue():
    rows, days = inputs()
    if MODE == "synthetic":
        prefix = (date.fromisoformat(days[0]) - timedelta(days=1)).isoformat()
        prices = {x["date"]: x for x in rows}
        prices[prefix] = {"open": 99.0, "high": 101.0, "low": 98.0, "close": 100.0}
        return prices
    if MODE == "lake_close":
        return {r["date"]: r for r in execution_inputs()[0]}
    result = {}
    cycle = TERMS["half_cycle"]
    for i, day in enumerate(days):
        close = TERMS["anchor"] + TERMS["step"] * (cycle - abs(i % (2 * cycle) - cycle))
        result[day] = {
            "open": close,
            "high": close + 3,
            "low": close - 3,
            "close": close,
        }
    return result


def replay_days():
    days = inputs()[1]
    return days if MODE == "synthetic" else days[1:]
