"""In-memory Tiingo daily data for the GEM lessons. No disk cache."""

import json
import os
from urllib.request import HTTPRedirectHandler, Request, build_opener

import numpy as np
import pandas as pd

VENUES = {"SPY": "NYSE_ARCA", "ACWX": "NASDAQ", "BIL": "NYSE_ARCA", "AGG": "NYSE_ARCA"}
START, END = "2013-12-31", "2024-12-31"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def daily(ticker):
    """Fetch prices and actions together. Never put credentials in the URL."""
    if ticker not in VENUES:
        raise ValueError("Unexpected ticker")
    request = Request(
        f"https://api.tiingo.com/tiingo/daily/{ticker}/prices?startDate={START}&endDate={END}",
        headers={
            "Authorization": "Token " + os.environ["TIINGO_TOKEN"],
            "Accept": "application/json",
        },
    )
    with build_opener(_NoRedirect()).open(request, timeout=60) as response:
        rows = json.load(response)
    return pd.DataFrame(rows)[["date", "close", "adjClose", "divCash", "splitFactor"]].rename(
        columns={"adjClose": "total", "divCash": "dividend", "splitFactor": "split"}
    )


def panel(prices, actions, sessions):
    """Check dates before joining the plugin's prices to the original action fields."""

    def align(data, fields):
        frame = data[["date", *fields]].copy()
        frame.index = pd.to_datetime(frame.pop("date"), utc=True).dt.tz_localize(None)
        if not frame.index.equals(sessions) or not np.isfinite(frame.to_numpy(dtype=float)).all():
            raise ValueError("Missing, duplicated, off-calendar or nonfinite data")
        return frame

    funds = {}
    for ticker in VENUES:
        frame = align(prices[ticker], ["close", "total"])
        events = align(actions[ticker], ["dividend", "split"])
        if (frame <= 0).any().any() or (events.dividend < 0).any() or (events.split <= 0).any():
            raise ValueError("Invalid price, distribution or split")
        if ticker != "BIL" and (events.split != 1).any():
            raise ValueError("Review conversion rules before simulating a traded ETF split")
        funds[ticker] = frame.join(events)
    result = pd.concat(funds, names=["symbol", "date"]).swaplevel().sort_index()
    result.attrs["gem_sessions"] = sessions
    return result
