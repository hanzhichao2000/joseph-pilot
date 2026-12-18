"""Inputs for the 2015–2024 China rotation. See china-etf/SOURCE.md for notices."""

import re
from pathlib import Path

import numpy as np
import pandas as pd
from sample import POOLS
from symbol_identity import native

SYMBOLS = POOLS["china"]
START, END = "2014-01-01", "2024-12-31"
FIRST = "2015-01-01"
LISTING = pd.Timestamp("2016-11-04")
HALTS = {
    "SSE.510500": ["2015-04-13", "2015-04-14"],
    "SSE.512100": ["2022-09-02"],
}
# Apply the conversion before the first close in new units.
CONVERSIONS = {
    ("2015-04-15", "SSE.510500"): 0.28032483,
    ("2022-08-29", "SSE.510500"): 1.14539,
    ("2022-09-05", "SSE.512100"): 0.36555,
}


def notice_location(symbol, folder):
    ticker = native(symbol).split(".")[0]
    return f"https://fundf10.eastmoney.com/fhsp_{ticker}.html", Path(folder) / f"{ticker}.html"


def distributions(folder):
    """Parse the four archived distribution pages. Amounts are per ten units."""
    pattern = r"(\d{4}-\d\d-\d\d) (\d{4}-\d\d-\d\d) 每10份派现金([\d.]+)元 (\d{4}-\d\d-\d\d)"
    for symbol, count in zip(SYMBOLS, [10, 11, 1, 0], strict=True):
        ticker = native(symbol).split(".")[0]
        html = notice_location(symbol, folder)[1].read_text(encoding="utf-8")
        text = " ".join(re.sub("<[^>]+>", " ", html).split())
        rows = [r for r in re.findall(pattern, text) if START <= r[1] <= END]
        if (
            "权益登记日" not in text
            or ticker not in text
            or len(rows) != count
        ):
            raise ValueError(f"Review the distribution history for {symbol}.")
        for record, ex, amount, pay in rows:
            yield (
                symbol,
                pd.Timestamp(record),
                pd.Timestamp(ex),
                float(amount) / 10,
                pd.Timestamp(pay),
            )


def history(raw, folder):
    """Require an exact post-listing grid, except for the three announced halts."""
    import exchange_calendars as xc

    dates = xc.get_calendar("XSHG", start=START, end=END).sessions
    parts = []
    for symbol in SYMBOLS:
        sessions = dates[dates >= LISTING] if symbol == "SSE.512100" else dates
        halts = pd.to_datetime(HALTS.get(symbol, []))
        rows = raw.loc[raw.symbol.isin([symbol, native(symbol)]), ["trade_date", "close", "volume"]].copy()
        rows.index = pd.to_datetime(rows.pop("trade_date"))
        rows = rows.sort_index()
        if not rows.index.equals(sessions.difference(halts)):
            raise ValueError(f"Unexpected session, missing price or duplicate for {symbol}.")
        if not np.isfinite(rows.values).all() or not rows.gt(0).all().all():
            raise ValueError(f"Invalid close or volume for {symbol}.")
        part = rows.reindex(sessions)
        part["tradable"] = ~sessions.isin(halts)
        part["close"] = part.close.ffill()  # valuation only on a suspended session
        part["volume"] = part.volume.fillna(0)
        part["symbol"] = symbol
        parts.append(part)
    frame = pd.concat(parts).rename_axis("date").set_index("symbol", append=True).sort_index()
    frame["round_up"] = False
    frame["dividend"], frame["payment"], frame["split"] = 0.0, pd.NaT, 1.0
    for symbol, record, ex, amount, pay in distributions(folder):
        if (
            dates[dates.get_loc(ex) - 1] != record
            or pay not in dates
            or pay < ex
            or not amount > 0
            or frame.at[(ex, symbol), "dividend"] != 0
        ):
            raise ValueError(f"Check distribution terms for {symbol} on {ex.date()}.")
        frame.loc[(ex, symbol), ["dividend", "payment"]] = [amount, pay]
    for (day, symbol), ratio in CONVERSIONS.items():
        frame.loc[(pd.Timestamp(day), symbol), ["split", "round_up"]] = [
            ratio,
            day.startswith("2022"),
        ]
    prior = frame.close.groupby(level=1).shift()
    growth = frame.close * frame.split / (prior - frame.dividend)
    if (growth.sub(1).abs() > 0.11).any():
        raise ValueError("Review unexplained price changes before ranking.")
    frame["total"] = growth.fillna(1).groupby(level=1).cumprod()
    return frame
