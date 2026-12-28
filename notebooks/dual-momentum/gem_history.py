"""In-memory Tiingo daily data for the GEM lessons. No disk cache."""

import json
import os
from urllib.request import HTTPRedirectHandler, Request, build_opener

import numpy as np
import pandas as pd
from symbol_identity import GEM_CLASSIC_POOL, native

START, END = "2008-12-01", "2025-12-31"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _prices(ticker, start, end):
    request = Request(
        f"https://api.tiingo.com/tiingo/daily/{ticker}/prices?startDate={start}&endDate={end}",
        headers={
            "Authorization": "Token " + os.environ["TIINGO_TOKEN"],
            "Accept": "application/json",
        },
    )
    with build_opener(_NoRedirect()).open(request, timeout=60) as response:
        return json.load(response)


def daily(ticker, pool=GEM_CLASSIC_POOL):
    """Fetch prices and actions together. Never put credentials in the URL."""
    if ticker not in pool:
        raise ValueError("Unexpected ticker")
    rows = _prices(native(ticker), START, END)
    return pd.DataFrame(rows)[["date", "close", "adjClose", "divCash", "splitFactor"]].rename(
        columns={"adjClose": "total", "divCash": "dividend", "splitFactor": "split"}
    )


def native_adj_open(ticker, start, end, pool=GEM_CLASSIC_POOL):
    """Return native Tiingo adjOpen indexed by session date, in memory only."""
    if ticker not in pool:
        raise ValueError("Unexpected ticker")
    rows = _prices(native(ticker), start, end)
    if not rows:
        raise ValueError("Invalid native adjOpen series")
    frame = pd.DataFrame(rows)
    if "adjOpen" not in frame or "date" not in frame:
        raise ValueError("Invalid native adjOpen series")
    index = pd.to_datetime(frame["date"].astype(str).str[:10])
    series = pd.Series(frame["adjOpen"].to_numpy(dtype=float), index=index, name="adjOpen")
    if (
        series.index.has_duplicates
        or not np.isfinite(series.to_numpy()).all()
        or (series <= 0).any()
    ):
        raise ValueError("Invalid native adjOpen series")
    return series.sort_index()


def derive_adj_open(frame):
    """Research-layer adjusted open from raw open and close and adjusted close."""
    for field in ("open", "close", "adj_close"):
        if field not in frame:
            raise ValueError(f"Missing {field} for adjusted open")
    if frame.empty or (frame[["open", "close", "adj_close"]] <= 0).any().any():
        raise ValueError("Invalid derived adjusted open")
    values = frame["open"] * frame["adj_close"] / frame["close"]
    if not np.isfinite(values.to_numpy()).all() or (values <= 0).any():
        raise ValueError("Invalid derived adjusted open")
    return values.rename("adj_open")


def reconcile_adj_open(derived, native, *, rtol=1e-9, atol=1e-9):
    """Compare derived adjusted open with native Tiingo adjOpen on identical dates."""
    if derived.empty or native.empty or not derived.index.is_unique or not native.index.is_unique:
        raise ValueError("adjusted open series must be nonempty with unique dates")
    derived = derived.sort_index()
    aligned = native.sort_index()
    if not derived.index.equals(aligned.index):
        raise ValueError("Derived and native adjusted open dates differ")
    if not np.isfinite(aligned.to_numpy()).all() or (aligned <= 0).any():
        raise ValueError("Invalid native adjusted open values")
    abs_diff = (derived - aligned).abs()
    rel_diff = abs_diff / aligned.abs()
    if not np.allclose(derived.to_numpy(), aligned.to_numpy(), rtol=rtol, atol=atol):
        raise ValueError(f"adjusted open mismatch: max abs diff {abs_diff.max():.6g}")
    return {
        "rows": len(derived),
        "max_abs_diff": float(abs_diff.max()),
        "max_rel_diff": float(rel_diff.max()),
        "rtol": rtol,
        "atol": atol,
        "matched": True,
    }


def panel(prices, actions, sessions, pool=GEM_CLASSIC_POOL):
    """Check dates before joining the plugin's prices to the original action fields."""

    def align(data, fields):
        frame = data[["date", *fields]].copy()
        frame.index = pd.to_datetime(frame.pop("date"), utc=True).dt.tz_localize(None)
        if not frame.index.equals(sessions) or not np.isfinite(frame.to_numpy(dtype=float)).all():
            raise ValueError("Missing, duplicated, off-calendar or nonfinite data")
        return frame

    funds = {}
    for ticker in pool:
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
