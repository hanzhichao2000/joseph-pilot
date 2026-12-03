"""Report observed index coverage and trailing monthly close changes."""

import argparse
import json
import math
import re
import sys
from datetime import date, datetime

import pandas as pd
from joseph_dal import RevisionVerificationError

from joseph_pilot.revision import load_revision
from joseph_pilot.runtime import Settings


def diagnose(
    revision: str, symbols: list[str], lookback: int, *, settings: Settings | None = None
) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", revision):
        raise ValueError("revision must be a DAL capability name")
    if len(symbols) < 2 or len(set(symbols)) != len(symbols):
        raise ValueError("provide at least two distinct symbols")
    if lookback < 1:
        raise ValueError("lookback must be positive")
    data = load_revision(revision, settings=settings)
    hashes = [entry.digest for entry in data.record.files if entry.path.endswith(".parquet")]
    bars = data.rows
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
        "revision_content_digest": data.record.content_digest,
        "coverage": coverage,
        "months": months,
        "limitations": "Observed closes only; calendar completeness, adjustment and point-in-time status are not established. Not a strategy or investment result.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", required=True)
    parser.add_argument("--lookback", type=int, required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    try:
        result = diagnose(args.revision, args.symbols, args.lookback)
    except (
        ValueError,
        TypeError,
        OSError,
        KeyError,
        RuntimeError,
        RevisionVerificationError,
    ) as exc:
        print(f"diagnostic failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
