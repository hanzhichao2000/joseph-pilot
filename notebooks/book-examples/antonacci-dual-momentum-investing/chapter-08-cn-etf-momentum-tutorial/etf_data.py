"""Input modes for the China ETF teaching example."""

import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq
from joseph_dal.verify import admit_receipt_file

INSTRUMENTS = {
    "510050.SH": "SSE 50",
    "510300.SH": "CSI 300",
    "510500.SH": "CSI 500",
    "512100.SH": "CSI 1000",
}
CAPABILITY = "etf_daily_inputs"


def read_revision(root, expected_id, lookback):
    if not expected_id:
        raise ValueError("Set PILOT_ETF_DAL_REVISION_ID to the expected revision ID.")
    revision = admit_receipt_file(Path(root), f"{CAPABILITY}.revision.json")
    record = revision.record
    if (
        record.capability_id != CAPABILITY
        or record.schema_version != "cne-etf-inputs-v1"
        or record.revision_id != expected_id
        or record.revision_id != f"{CAPABILITY}:{record.content_digest}"
    ):
        raise ValueError("ETF DAL revision does not match the expected capability, schema and pin.")

    def rows(name, columns):
        with revision.open_verified(name) as file:
            return pq.read_table(file, columns=columns).to_pylist()

    sessions = sorted(
        row["trade_date"].isoformat()
        for row in rows("trading-calendar.parquet", ["trade_date", "is_trading"])
        if row["is_trading"]
    )
    if len(sessions) <= lookback + 2 or len(set(sessions)) != len(sessions):
        raise ValueError(
            "The DAL calendar needs unique sessions and enough warm-up and replay days."
        )

    bars = {symbol: {} for symbol in INSTRUMENTS}
    for row in rows("daily-bars.parquet", ["symbol", "trade_date", "close", "volume"]):
        symbol, day = row["symbol"], row["trade_date"].isoformat()
        if symbol in bars:
            if day in bars[symbol]:
                raise ValueError(f"Duplicate DAL bar: {symbol} {day}")
            bars[symbol][day] = (row["close"], row["volume"])

    adjusted = {symbol: {} for symbol in INSTRUMENTS}
    for row in rows("total-return.parquet", ["symbol", "trade_date", "adj_close", "adj_is_exact"]):
        symbol, day = row["symbol"], row["trade_date"].isoformat()
        if symbol not in adjusted:
            continue
        price = row["adj_close"]
        if (
            day in adjusted[symbol]
            or row["adj_is_exact"] is not True
            or price is None
            or not math.isfinite(price)
            or price <= 0
        ):
            raise ValueError(f"Invalid DAL total-return close: {symbol} {day}")
        adjusted[symbol][day] = price

    session_set = set(sessions)
    if any(
        bars[symbol].keys() != session_set or adjusted[symbol].keys() != session_set
        for symbol in INSTRUMENTS
    ):
        raise ValueError("DAL revision lacks complete raw and total-return bars for the four ETFs.")

    dividends = json.loads(revision.read_bytes("dividends.json"))
    if dividends["currency"] != "CNY" or dividends["amount_basis"] != "per_unit":
        raise ValueError("The ETF ledger expects cash dividends in CNY per share.")
    cash_events = [
        (
            e["symbol"],
            e["ex_date"],
            e["record_date"],
            e["payment_date"],
            float(e["cash_yuan_per_unit"]),
        )
        for e in dividends["events"]
        if e["symbol"] in INSTRUMENTS
    ]
    return {
        "sessions": sessions,
        "start": sessions[lookback + 1],
        "end": sessions[-1],
        "bars": bars,
        "dividends": cash_events,
        "splits": [],
        "adjusted": adjusted,
    }


def fixture(lookback):
    import pandas as pd

    sessions = pd.bdate_range("2023-01-02", periods=680).strftime("%Y-%m-%d").tolist()
    bars = {}
    for j, symbol in enumerate(INSTRUMENTS):
        bars[symbol] = {
            day: [round((3 + j) * math.exp(0.09 * math.sin(i / 30 + j) + i * 0.0004), 6), 10000]
            for i, day in enumerate(sessions)
            if j < 3 or i >= 90
        }
    return {
        "sessions": sessions,
        "start": sessions[max(130, lookback + 1)],
        "end": sessions[-1],
        "bars": bars,
        "dividends": [],
        "splits": [],
    }


def export_source(config, lookback):
    exporter_python = os.environ.get("PILOT_ETF_EXPORT_PYTHON", sys.executable)
    exporter = Path(__file__).with_name("download_dal.py")
    with tempfile.TemporaryDirectory(prefix="pilot-etf-") as directory:
        root = Path(directory) / "inputs"
        export = subprocess.run(
            [exporter_python, str(exporter), "--config", config, "--output", str(root)],
            stdout=subprocess.PIPE,
            text=True,
            check=True,
        )
        revision_id = export.stdout.strip()
        return read_revision(root, revision_id, lookback), revision_id


def load_input(lookback, *, mode):
    if os.environ.get("PILOT_ETF_SNAPSHOT"):
        raise ValueError(
            "The notebook requires a verified Joseph DAL revision for historical data."
        )
    config = os.environ.get("PILOT_ETF_SOURCE_CONFIG")
    root = os.environ.get("PILOT_ETF_DAL_ROOT")
    expected_id = os.environ.get("PILOT_ETF_DAL_REVISION_ID")
    if mode == "dal":
        if config:
            if root or expected_id:
                raise ValueError("Choose either a DAL source configuration or a saved export.")
            snapshot, expected_id = export_source(config, lookback)
        elif root and expected_id:
            snapshot = read_revision(root, expected_id, lookback)
        else:
            raise ValueError(
                "Set PILOT_ETF_SOURCE_CONFIG to export from your data source, or set both "
                "PILOT_ETF_DAL_ROOT and PILOT_ETF_DAL_REVISION_ID to replay a saved export."
            )
        return snapshot, f"verified Joseph DAL revision {expected_id}"
    if mode != "synthetic":
        raise ValueError("Choose the dal or synthetic data mode.")
    if config or root or expected_id:
        raise ValueError("Choose DAL mode when configuring a historical data source.")
    snapshot = fixture(lookback)
    digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    return snapshot, f"synthetic demonstration · SHA-256 {digest}"


def market_series(snapshot):
    """Build marked prices and raw cash events. Check exported total returns when available."""
    bars, sessions = snapshot["bars"], snapshot["sessions"]
    valid_sessions = set(sessions)
    splits = {}
    for symbol, day, value in snapshot["splits"]:
        if day not in valid_sessions or day not in bars.get(symbol, {}):
            raise ValueError(f"Missing bar for split: {symbol} {day}")
        ratio = float(value)
        if (symbol, day) in splits or not math.isfinite(ratio) or ratio <= 0:
            raise ValueError(f"Invalid or duplicate split: {symbol} {day}")
        splits[symbol, day] = ratio

    distributions = {}
    records, ex_dates, payments = defaultdict(list), defaultdict(list), defaultdict(list)
    for event_id, (symbol, ex, record, payment, value) in enumerate(snapshot["dividends"]):
        if (
            not record < ex <= payment
            or record not in valid_sessions
            or (payment <= sessions[-1] and payment not in valid_sessions)
        ):
            raise ValueError(
                f"Unsupported dividend dates for {symbol}: require record < ex <= payment on sessions"
            )
        if ex not in valid_sessions or ex not in bars.get(symbol, {}):
            raise ValueError(f"Missing bar for dividend ex-date: {symbol} {ex}")
        key = (symbol, ex)
        if key in distributions:
            raise ValueError(f"Multiple cash dividends on one ex-date: {symbol} {ex}")
        amount = float(value)
        if key in splits or not math.isfinite(amount) or amount <= 0:
            raise ValueError(f"Unsupported cash dividend or simultaneous split: {symbol} {ex}")
        distributions[key] = amount
        records[record].append((event_id, symbol, amount))
        ex_dates[ex].append(event_id)
        payments[payment].append(event_id)

    marks = {symbol: {} for symbol in bars}
    total_return = {symbol: {} for symbol in bars}
    for symbol, by_date in bars.items():
        close = None
        factor = 1.0
        for day in sessions:
            if day in by_date:
                previous_close = close
                close, volume = map(float, by_date[day])
                if (
                    not math.isfinite(close)
                    or close <= 0
                    or not math.isfinite(volume)
                    or volume < 0
                ):
                    raise ValueError(f"Invalid close or volume for {symbol} on {day}")
                distribution = distributions.get((symbol, day), 0.0)
                if distribution:
                    if previous_close is None or not 0 < distribution < previous_close:
                        raise ValueError(f"Invalid ex-date distribution for {symbol} on {day}")
                    factor *= previous_close / (previous_close - distribution)
                factor *= splits.get((symbol, day), 1.0)
            if close is not None:
                marks[symbol][day] = close
                total_return[symbol][day] = close * factor

    if adjusted := snapshot.get("adjusted"):
        baseline = sessions[0]
        for symbol in bars:
            own = total_return[symbol]
            pinned = adjusted[symbol]
            for day in sessions:
                if not math.isclose(
                    own[day] / own[baseline], pinned[day] / pinned[baseline], rel_tol=1e-10
                ):
                    raise ValueError(
                        f"DAL adjustment for {symbol} on {day} differs from the cash-event ledger."
                    )
        total_return = adjusted
    return marks, total_return, splits, records, ex_dates, payments
