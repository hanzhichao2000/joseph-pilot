"""Shared lesson constants and checks for supplied historical sessions."""

import numpy as np
import pandas as pd
from symbol_identity import CHINA_POOL, GEM_POOL

POOLS = {"gem": list(GEM_POOL), "china": list(CHINA_POOL)}
CAPITAL = 100_000


def window(frame, case):
    if case == "gem":
        if "gem_sessions" not in frame.attrs:
            raise ValueError("Supply the historical GEM trading calendar.")
        dates = frame.attrs["gem_sessions"]
        expected = pd.MultiIndex.from_product([dates, sorted(POOLS[case])])
        if not frame.index.equals(expected):
            raise ValueError("Check historical trading dates and ETF coverage")
        return dates, dates.searchsorted("2015-01-01")
    validate(frame, case)
    return pd.DatetimeIndex(frame.attrs["calendar"]), 181


def validate(frame, case):
    if "calendar" not in frame.attrs:
        raise ValueError("Supply the historical ETF trading calendar.")
    dates = pd.DatetimeIndex(frame.attrs["calendar"])
    expected = pd.MultiIndex.from_product([dates, sorted(POOLS[case])], names=["date", "symbol"])
    if not frame.index.is_unique:
        raise ValueError("Duplicate date/symbol. Resolve competing rows at source.")
    if not frame.index.equals(expected):
        raise ValueError("Check universe mapping, sorted dates and gaps including warm-up.")
    if (
        set(frame) != {"close", "total", "dividend", "split", "payment"}
        or not np.isfinite(frame.drop(columns="payment").values).all()
    ):
        raise ValueError("Restore all finite price and action fields.")
    if (
        (frame[["close", "total"]] <= 0).any().any()
        or (frame.dividend < 0).any()
        or not frame.split.isin([1, 2]).all()
    ):
        raise ValueError("Check raw prices, total returns and actions.")
    prior = frame.groupby(level=1).shift()
    implied = frame.close / (prior.close - frame.dividend)
    if not np.allclose(implied, frame.total / prior.total, equal_nan=True, rtol=0, atol=1e-12):
        raise ValueError("Conflicting prices and corporate actions. Reconcile before replay.")
