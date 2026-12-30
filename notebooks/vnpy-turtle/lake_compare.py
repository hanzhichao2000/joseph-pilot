"""Compare the independent reference input with explicit, pinned Lake reads."""

import contextlib
import csv
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from lesson import config, load_input, run, synthetic

CAPABILITIES = {"future-bar", "future-contract-catalog", "trading-calendar"}


def pins(path, expected_hash):
    raw = Path(path).read_bytes()
    if (
        not re.fullmatch(r"[0-9a-f]{64}", expected_hash)
        or hashlib.sha256(raw).hexdigest() != expected_hash
    ):
        raise ValueError("pin manifest digest mismatch")
    entries = list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
    if not entries or any(not {"root", "pin"} <= row.keys() for row in entries):
        raise ValueError("invalid pin manifest")
    seen, groups = set(), set()
    for row in entries:
        root = Path(row["root"])
        cap = root.name
        pin = row["pin"]
        if (
            cap not in CAPABILITIES
            or not re.fullmatch(r"[0-9a-f]{64}", pin)
            or (str(root), pin) in seen
        ):
            raise ValueError("invalid, duplicate, or unsupported pin")
        seen.add((str(root), pin))
        groups.add(cap)
        raw_pin = (root / (pin + ".json")).read_bytes()
        if hashlib.sha256(raw_pin).hexdigest() != pin:
            raise ValueError("snapshot digest mismatch")
        yield cap, root, pin, json.loads(raw_pin)
    if groups != CAPABILITIES:
        raise ValueError("missing pin capability")


def check_calendar(calendar, start, end):
    first = date.fromisoformat(start)
    count = (date.fromisoformat(end) - first).days + 1
    if sorted(str(r["day"]) for r in calendar) != [
        (first + timedelta(days=i)).isoformat() for i in range(count)
    ] or any(type(r.get("is_trading")) is not bool for r in calendar):
        raise ValueError("calendar dates must be complete and unique")


def check_membership(catalog):
    for row in catalog:
        if (
            not row.get("listing_date")
            or not row.get("maturity_date")
            or not date.fromisoformat(str(row["listing_date"]))
            <= date.fromisoformat(str(row["day"]))
            <= date.fromisoformat(str(row["maturity_date"]))
        ):
            raise ValueError("outside contract lifetime")


def read_plugin(path, expected_hash, start, end, symbol, *, execution=False):
    from joseph_dal_lake import DAL_PROVIDERS
    from joseph_dal_lake.library import _scope_from_json

    if date.fromisoformat(start) > date.fromisoformat(end):
        raise ValueError("invalid date range")
    series = {"future-bar": [], "future-contract-catalog": [], "trading-calendar": []}
    for cap, root, pin, doc in pins(path, expected_hash):
        catalog_symbol = symbol.rsplit(".", 1)[0] + ".IF"
        wanted = symbol if cap == "future-bar" else catalog_symbol
        scope = [x for x in doc["scope"] if cap == "trading-calendar" or x.get("symbol") == wanted]
        if not scope:
            raise ValueError("pin lacks expected scope")
        spec = DAL_PROVIDERS["lake_" + cap.replace("-", "_")].create(root=str(root), pin=pin)
        with contextlib.redirect_stderr(io.StringIO()):
            result = spec.fetch(_scope_from_json(scope))
        for row in result.rows:
            day = str(row["day"])
            if start <= day <= end and (cap == "trading-calendar" or row.get("symbol") == symbol):
                series[cap].append(row)
    bars = sorted(series["future-bar"], key=lambda r: str(r["day"]))
    catalog = sorted(series["future-contract-catalog"], key=lambda r: str(r["day"]))
    check_calendar(series["trading-calendar"], start, end)
    sessions = sorted(str(r["day"]) for r in series["trading-calendar"] if r["is_trading"])
    bar_days = [str(r["day"]) for r in bars]
    catalog_days = [str(r["day"]) for r in catalog]
    if (
        not sessions
        or sessions != sorted(set(sessions))
        or sessions[0] != start
        or sessions[-1] != end
        or bar_days != sessions
        or catalog_days != sessions
    ):
        raise ValueError("calendar, bar and contract dates do not match exactly")
    if any(
        not (
            r.get("multiplier")
            and r["multiplier"] > 0
            and r.get("tick_size")
            and r["tick_size"] > 0
        )
        for r in catalog
    ):
        raise ValueError("invalid contract metadata")
    check_membership(catalog)
    contract = config()["contract"]
    if any(
        float(r["multiplier"]) != contract["size"] or float(r["tick_size"]) != contract["tick"]
        for r in catalog
    ):
        raise ValueError("contract size or tick differs from the study")
    if any(
        r.get("known_at") is None or r["known_at"].isoformat() != str(r["day"]) + "T17:00:00+08:00"
        for r in bars
    ):
        raise ValueError("expected the study's 17:00 Shanghai availability assumption")
    for bar in bars:
        clocks = bar.get("field_known_at") or {}
        if any(
            clocks.get(key) is None or clocks[key] > bar["known_at"]
            for key in ("open", "high", "low", "close")
        ):
            raise ValueError("missing or late field availability")
    rows = [
        dict(
            date=str(r["day"]),
            symbol=symbol.rsplit(".", 1)[-1],
            **{k: float(r[k]) for k in ("open", "high", "low", "close")},
        )
        for r in bars
    ]
    if execution:
        from datetime import datetime
        from math import isfinite

        keys = ("open", "high", "low", "close", "volume", "settle", "open_interest", "amount")
        for item, bar in zip(rows, bars, strict=True):
            stamp = datetime.fromisoformat(str(bar["timestamp"]))
            if stamp != bar["known_at"] or any(
                bar["field_known_at"].get(k) != stamp or bar.get(k) is None or not isfinite(bar[k])
                for k in keys
            ):
                raise ValueError("incomplete close confirmation")
            if (
                bar["volume"] < 0
                or bar["open_interest"] < 0
                or bar["settle"] <= 0
                or not 0
                < bar["low"]
                <= min(bar["open"], bar["close"])
                <= max(bar["open"], bar["close"])
                <= bar["high"]
            ):
                raise ValueError("invalid daily execution observation")
            item.update({key: float(bar[key]) for key in keys})
            for key in (
                "amount_basis",
                "amount_derived_from",
                "amount_exact",
                "amount_estimator",
                "amount_estimator_version",
            ):
                item[key] = bar[key]
            item.update(
                timestamp=stamp.isoformat(),
                known_at=bar["known_at"].isoformat(),
                availability={k: bar["field_known_at"][k].isoformat() for k in keys},
            )
    return rows, sessions


def compare(settings, reference_rows, reference_sessions, lake_rows, lake_sessions, mode):
    from itertools import zip_longest

    for label, left, right in [
        ("sessions", reference_sessions, lake_sessions),
        ("bars", reference_rows, lake_rows),
    ]:
        for index, (lhs, rhs) in enumerate(zip_longest(left, right)):
            if lhs != rhs:
                raise ValueError(f"reference and Lake inputs differ in {label} at index {index}")
    a = run(reference_rows, reference_sessions, settings)
    b = run(lake_rows, lake_sessions, settings)
    for index, (lhs, rhs) in enumerate(zip_longest(a.trace, b.trace)):
        if lhs != rhs:
            raise ValueError(f"first signal mismatch at index {index}")
    if a.positions != b.positions or a.units != b.units:
        raise ValueError("reference and Lake strategy trajectories differ")
    return {
        "mode": mode,
        "sessions": len(lake_sessions),
        "input_match": True,
        "trace_match": True,
        "attempts": len(a.trace),
        "accepted": sum(item["accepted"] for item in a.trace),
    }


def execute(settings):
    mode = os.environ.get("TURTLE_03_MODE", "synthetic")
    if mode == "synthetic":
        if any(
            os.environ.get(key)
            for key in (
                "TURTLE_INPUT_ADAPTER",
                "TURTLE_PIN_MANIFEST",
                "TURTLE_PIN_MANIFEST_SHA256",
                "TURTLE_START",
                "TURTLE_END",
                "TURTLE_LAKE_PYTHON",
            )
        ):
            raise ValueError(
                "unset private inputs for synthetic mode or explicitly select lake mode"
            )
        rows, sessions = synthetic(settings["symbol"])
        return compare(settings, rows, sessions, list(rows), list(sessions), mode)
    if mode != "lake":
        raise ValueError("TURTLE_03_MODE must be synthetic or lake")
    if not os.environ.get("TURTLE_INPUT_ADAPTER"):
        raise ValueError("independent reference input adapter is required")
    for key in (
        "TURTLE_PIN_MANIFEST",
        "TURTLE_PIN_MANIFEST_SHA256",
        "TURTLE_START",
        "TURTLE_END",
        "TURTLE_LAKE_PYTHON",
    ):
        if not os.environ.get(key):
            raise ValueError(f"{key} is required")
    ref_rows, ref_sessions, label = load_input(settings["symbol"])
    if label != "private in-memory":
        raise ValueError("private reference input required")
    lake_rows, lake_sessions = plugin_input()
    return compare(settings, ref_rows, ref_sessions, lake_rows, lake_sessions, mode)


def plugin_input(*, execution=False):
    """Read verified research bars through the isolated plugin process."""
    child = subprocess.run(
        [
            os.environ["TURTLE_LAKE_PYTHON"],
            "-B",
            str(Path(__file__).resolve()),
            "--read-execution" if execution else "--read-plugin",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    lake_rows, lake_sessions = json.loads(child.stdout)
    return lake_rows, lake_sessions


if __name__ == "__main__":
    if sys.argv[1:] not in (["--read-plugin"], ["--read-execution"]) or not stat.S_ISFIFO(
        os.fstat(1).st_mode
    ):
        raise SystemExit("expected --read-plugin")
    data = read_plugin(
        os.environ["TURTLE_PIN_MANIFEST"],
        os.environ["TURTLE_PIN_MANIFEST_SHA256"],
        os.environ["TURTLE_START"],
        os.environ["TURTLE_END"],
        "CFFEX.IF2209",
        execution=sys.argv[1] == "--read-execution",
    )
    print(json.dumps(data))
