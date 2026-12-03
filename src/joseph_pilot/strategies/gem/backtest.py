"""GEM monthly signals and ledger.

``month_ends`` must come from a trusted exchange calendar supplied by the caller. These
utilities only check that closes match those sessions; they do not derive or validate the
calendar.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from joseph_pilot.strategies.gem.signals import select_holding

_TICKERS = ["SPY", "ACWX", "BIL", "AGG"]


def _validate_closes(closes: pd.DataFrame, month_ends: pd.DatetimeIndex) -> None:
    if not isinstance(closes.index, pd.DatetimeIndex) or closes.empty:
        raise ValueError("closes must have a nonempty DatetimeIndex")
    months = closes.index.to_period("M")
    if not closes.index.is_monotonic_increasing or months.has_duplicates:
        raise ValueError("closes must have one ordered observation per month")
    if len(months) > 1 and not (np.diff(months.asi8) == 1).all():
        raise ValueError("closes must not skip months")
    if not closes.columns.is_unique or set(closes.columns) != set(_TICKERS):
        raise ValueError("closes must contain SPY, ACWX, BIL, and AGG")
    if not closes.index.equals(month_ends):
        raise ValueError("closes must contain exactly the supplied month-end sessions")
    try:
        values = closes[_TICKERS].to_numpy(dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("closes must contain positive finite numbers") from exc
    if not np.isfinite(values).all() or (values <= 0).any():
        raise ValueError("closes must contain positive finite numbers")


def build_monthly_signals(
    month_end_closes: pd.DataFrame, *, month_ends: pd.DatetimeIndex
) -> pd.DataFrame:
    _validate_closes(month_end_closes, month_ends)
    if len(month_end_closes) < 13:
        raise ValueError(
            f"closes need 12 warm-up months plus a signal month; got {len(month_end_closes)}"
        )
    returns = (
        month_end_closes[["SPY", "ACWX", "BIL"]]
        .astype(float)
        .pct_change(periods=12, fill_method=None)
        .iloc[12:]
    )
    if not np.isfinite(returns.to_numpy()).all():
        raise ValueError("12-month return is non-finite")
    tickers = {"us": "SPY", "international": "ACWX", "bonds": "AGG"}
    returns["holding"] = [
        tickers[select_holding(row.SPY, row.ACWX, row.BIL, mode="us_gate", period=str(date))]
        for date, row in returns.iterrows()
    ]
    return returns


def run_gem(
    month_end_closes: pd.DataFrame,
    signals: pd.DataFrame,
    *,
    month_ends: pd.DatetimeIndex,
    initial_cash: float = 10_000_000,
) -> pd.DataFrame:
    _validate_closes(month_end_closes, month_ends)
    if not math.isfinite(initial_cash) or initial_cash <= 0:
        raise ValueError("initial_cash must be positive and finite")
    if not isinstance(signals.index, pd.DatetimeIndex) or signals.empty:
        raise ValueError("signals must have a nonempty DatetimeIndex")
    positions = month_end_closes.index.get_indexer(signals.index)
    if (positions < 0).any() or (np.diff(positions) != 1).any():
        raise ValueError("signal dates must be consecutive close dates")
    if "holding" not in signals or not signals["holding"].isin(["SPY", "ACWX", "AGG"]).all():
        raise ValueError("signals must contain valid holdings")
    holdings = signals["holding"].tolist()
    values = [float(initial_cash)]
    returns = [float("nan")]
    for i in range(1, len(signals)):
        ticker = holdings[i - 1]
        change = (
            float(month_end_closes.loc[signals.index[i], ticker])
            / float(month_end_closes.loc[signals.index[i - 1], ticker])
            - 1
        )
        returns.append(change)
        values.append(values[-1] * (1 + change))
    return pd.DataFrame(
        {"holding": [None, *holdings[:-1]], "return": returns, "value": values},
        index=signals.index,
    )


def summarize_gem(ledger: pd.DataFrame, *, initial_cash: float = 10_000_000) -> pd.Series:
    """Summarize performance; max_drawdown is non-positive (zero means no drawdown)."""
    if ledger.empty or not math.isfinite(initial_cash) or initial_cash <= 0:
        raise ValueError("ledger must be nonempty and initial_cash positive and finite")
    monthly_returns = ledger["return"].dropna()
    volatility = monthly_returns.std(ddof=1)
    sharpe = (
        monthly_returns.mean() / volatility * math.sqrt(12)
        if len(monthly_returns) >= 2 and volatility > 0
        else float("nan")
    )
    ending = float(ledger["value"].iloc[-1])
    drawdown = ledger["value"] / ledger["value"].cummax() - 1
    return pd.Series(
        {
            "ending_value": ending,
            "profit_usd": ending - initial_cash,
            "total_return": ending / initial_cash - 1,
            "sharpe": sharpe,
            "max_drawdown": float(drawdown.min()),
        }
    )
