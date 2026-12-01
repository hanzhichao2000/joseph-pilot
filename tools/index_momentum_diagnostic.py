"""Report observed index coverage and trailing monthly close changes."""

import argparse
import hashlib
import json
import math
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd


def diagnose(files: list[Path], symbols: list[str], lookback: int) -> dict:
    if len(symbols) < 2 or len(set(symbols)) != len(symbols):
        raise ValueError("provide at least two distinct symbols")
    if lookback < 1:
        raise ValueError("lookback must be positive")
    hashes = []
    frames = []
    for path in files:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        hashes.append(digest.hexdigest())
        frames.append(pd.read_parquet(path, columns=["symbol", "trade_date", "close"]))
    bars = pd.concat(frames, ignore_index=True)
    bars = bars[bars["symbol"].isin(symbols)].copy()
    if set(bars["symbol"]) != set(symbols):
        raise ValueError("each requested symbol must have observations")

    def date_text(value: object) -> str:
        if isinstance(value, datetime):
            raise TypeError("invalid trade date: timestamps are not supported")
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, str) and len(value) == 10:
            return value
        raise ValueError("invalid trade date: expected a date or YYYY-MM-DD string")

    text = bars["trade_date"].map(date_text)
    bars["trade_date"] = pd.to_datetime(text, format="%Y-%m-%d", errors="coerce")
    if not text.eq(bars["trade_date"].dt.strftime("%Y-%m-%d")).all():
        raise ValueError("invalid trade date: expected YYYY-MM-DD")
    bars["close"] = pd.to_numeric(bars["close"], errors="coerce")
    if (
        bars["trade_date"].isna().any()
        or not bars["close"].map(lambda value: math.isfinite(value) and value > 0).all()
    ):
        raise ValueError("invalid trade date or close")
    if bars.duplicated(["symbol", "trade_date"]).any():
        raise ValueError("duplicate symbol and trade date")
    prices = bars.pivot(index="trade_date", columns="symbol", values="close").sort_index()
    if prices.isna().any().any():
        raise ValueError("symbols have different observation dates")
    periods = prices.index.to_period("M")
    monthly = prices.groupby(periods).last()
    if len(monthly) != len(pd.period_range(monthly.index.min(), monthly.index.max(), freq="M")):
        raise ValueError("missing observation month")
    returns = monthly / monthly.shift(lookback) - 1
    if not returns.iloc[lookback:].map(math.isfinite).all().all():
        raise ValueError("non-finite return from monthly close calculation")
    coverage = {
        symbol: {
            "rows": len(prices),
            "first": prices.index.min().date().isoformat(),
            "last": prices.index.max().date().isoformat(),
        }
        for symbol in symbols
    }
    months = [
        {
            "month": str(month),
            "returns": {
                symbol: None if pd.isna(row[symbol]) else float(row[symbol]) for symbol in symbols
            },
        }
        for month, row in returns.iterrows()
    ]
    return {
        "label": "diagnostic_only",
        "lookback_months": lookback,
        "input_sha256": hashes,
        "coverage": coverage,
        "months": months,
        "limitations": "Observed closes only; calendar completeness, adjustment and point-in-time status are not established. Not a strategy or investment result.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", required=True)
    parser.add_argument("--lookback", type=int, required=True)
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        result = diagnose(args.files, args.symbols, args.lookback)
    except (ValueError, TypeError, OSError, KeyError) as exc:
        print(f"diagnostic failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
