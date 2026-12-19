"""Local retained Tiingo data for GEM lessons; no network access."""

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
from symbol_identity import GEM_POOL, native

START, END = "2013-12-31", "2024-12-31"


def _frame(rows):
    frame = pd.DataFrame(rows)
    frame = frame[(frame.date >= START) & (frame.date <= END)].copy()
    extras = frame.pop("extra").apply(pd.Series)
    extras = extras.rename(columns={"divCash": "dividend", "splitFactor": "split"})
    if {"dividend", "split"}.issubset(extras.columns) and extras[["dividend", "split"]].notna().all().all():
        frame["dividend"] = extras["dividend"]
        frame["split"] = extras["split"]
    else:
        raise ValueError("Missing corporate actions; provide complete dividend and split records")
    return frame.rename(columns={"adj_close": "total"})


def daily(ticker):
    """Read retained prices; require complete corporate actions."""
    if ticker not in GEM_POOL:
        raise ValueError("Unexpected ticker")
    path = Path(os.environ["TIINGO_DAILY_DIR"]) / native(ticker) / "bars.jsonl"
    return _frame([json.loads(line) for line in path.read_text().splitlines()])


def dal_daily(ticker):
    """Use the official DAL retained-data reader, applying the same action policy."""
    from joseph_dal_tiingo.batch import retained_rows

    root = Path(os.environ["TIINGO_DAILY_DIR"])
    return _frame([row for _, _, row in retained_rows(root, ticker)])


def panel(prices, actions, sessions):
    """Check dates before joining prices and action inputs."""
    def align(data, fields):
        frame = data[["date", *fields]].copy()
        frame.index = pd.to_datetime(frame.pop("date"), utc=True).dt.tz_localize(None)
        if not frame.index.equals(sessions) or not np.isfinite(frame.to_numpy(dtype=float)).all():
            raise ValueError("Missing, duplicated, off-calendar or nonfinite data")
        return frame

    funds = {}
    for ticker in GEM_POOL:
        frame = align(prices[ticker], ["close", "total"])
        events = align(actions[ticker], ["dividend", "split"])
        if (frame <= 0).any().any() or (events.dividend < 0).any() or (events.split <= 0).any():
            raise ValueError("Invalid price, distribution or split")
        if ticker != "NYSE_ARCA.BIL" and (events.split != 1).any():
            raise ValueError("Review conversion rules before simulating a traded ETF split")
        funds[ticker] = frame.join(events)
    result = pd.concat(funds, names=["symbol", "date"]).swaplevel().sort_index()
    result.attrs["gem_sessions"] = sessions
    return result
