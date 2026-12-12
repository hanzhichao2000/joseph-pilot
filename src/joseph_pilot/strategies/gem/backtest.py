"""GEM monthly signals and ledger.

``month_ends`` must come from a trusted exchange calendar supplied by the caller. These
utilities only check that closes match those sessions; they do not derive or validate the
calendar.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from joseph_pilot.strategies.gem.inputs import normalize_closes, normalize_vintages
from joseph_pilot.strategies.gem.signals import select_holding


def build_monthly_signals(
    month_end_closes: pd.DataFrame, *, month_ends: pd.DatetimeIndex
) -> pd.DataFrame:
    normalize_closes(month_end_closes, month_ends)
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
    returns["cutoff"] = returns.index
    returns.attrs.update(timing="idealized month-end", executable_pit=False)
    return returns


def build_vintage_signals(rows: pd.DataFrame, *, month_ends: pd.DatetimeIndex) -> pd.DataFrame:
    if len(month_ends) < 13:
        raise ValueError("closes need 12 warm-up months plus a signal month")
    signals = []
    for i in range(12, len(month_ends)):
        window = month_ends[i - 12 : i + 1]
        closes = normalize_vintages(rows, window, cutoff=month_ends[i])
        signals.append(build_monthly_signals(closes, month_ends=window))
    result = pd.concat(signals)
    result.attrs.update(timing="idealized month-end", executable_pit=False)
    return result


def vintage_replay_closes(rows: pd.DataFrame, *, month_ends: pd.DatetimeIndex) -> pd.DataFrame:
    """Freeze each close at its own cutoff; later corrections do not restate NAV."""
    return pd.concat(
        [
            normalize_vintages(rows, month_ends[i : i + 1], cutoff=date)
            for i, date in enumerate(month_ends)
        ]
    )


def run_vintage_gem(
    rows: pd.DataFrame,
    signals: pd.DataFrame,
    *,
    month_ends: pd.DatetimeIndex,
    initial_cash: float = 10_000_000,
    one_way_bps: float = 0,
    charge_initial_entry: bool = False,
) -> pd.DataFrame:
    return run_gem(
        vintage_replay_closes(rows, month_ends=month_ends),
        signals,
        month_ends=month_ends,
        initial_cash=initial_cash,
        one_way_bps=one_way_bps,
        charge_initial_entry=charge_initial_entry,
    )


def run_gem(
    month_end_closes: pd.DataFrame,
    signals: pd.DataFrame,
    *,
    month_ends: pd.DatetimeIndex,
    initial_cash: float = 10_000_000,
    one_way_bps: float = 0,
    charge_initial_entry: bool = False,
) -> pd.DataFrame:
    """Replay monthly holdings with fees paid from the account, without leverage.

    Entry is free unless explicitly charged. At rate r, a charged purchase invests
    available cash / (1+r); a switch sells the full holding for NAV * (1-r), then
    purchases with the proceeds. Turnover is gross sale plus purchase notional divided
    by pre-trade NAV. Trades and their costs appear on the following return row; the
    final signal is not traded without a subsequent return period. Returns are net.
    """
    normalize_closes(month_end_closes, month_ends)
    if not math.isfinite(initial_cash) or initial_cash <= 0:
        raise ValueError("initial_cash must be positive and finite")
    if not isinstance(signals.index, pd.DatetimeIndex) or signals.empty:
        raise ValueError("signals must have a nonempty DatetimeIndex")
    positions = month_end_closes.index.get_indexer(signals.index)
    if (positions < 0).any() or (np.diff(positions) != 1).any():
        raise ValueError("signal dates must be consecutive close dates")
    if "holding" not in signals or not signals["holding"].isin(["SPY", "ACWX", "AGG"]).all():
        raise ValueError("signals must contain valid holdings")
    if (
        isinstance(one_way_bps, bool)
        or not isinstance(one_way_bps, (int, float))
        or not math.isfinite(one_way_bps)
        or not 0 <= one_way_bps < 10_000
    ):
        raise ValueError("one_way_bps must be finite and between 0 and 10000")
    if not isinstance(charge_initial_entry, bool):
        raise ValueError("charge_initial_entry must be a boolean")  # noqa: TRY004
    rate = one_way_bps / 10_000
    holdings = signals["holding"].tolist()
    values = [float(initial_cash)]
    returns = [float("nan")]
    turnover = [0.0]
    for i in range(1, len(signals)):
        ticker = holdings[i - 1]
        factor = 1.0
        traded = 0.0
        if i == 1:
            if charge_initial_entry:
                factor = 1 / (1 + rate)
            traded = factor
        elif ticker != holdings[i - 2]:
            factor = (1 - rate) / (1 + rate)
            traded = 1 + factor
        change = (
            float(month_end_closes.loc[signals.index[i], ticker])
            / float(month_end_closes.loc[signals.index[i - 1], ticker])
            - 1
        )
        returns.append(factor * (1 + change) - 1)
        turnover.append(traded)
        values.append(values[-1] * (1 + returns[-1]))
    ledger = pd.DataFrame(
        {
            "holding": [None, *holdings[:-1]],
            "return": returns,
            "value": values,
            "turnover": turnover,
        },
        index=signals.index,
    )
    ledger.attrs.update(timing=signals.attrs.get("timing", "unknown"), executable_pit=False)
    return ledger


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
    summary = pd.Series(
        {
            "ending_value": ending,
            "profit_usd": ending - initial_cash,
            "total_return": ending / initial_cash - 1,
            "sharpe": sharpe,
            "max_drawdown": float(drawdown.min()),
        }
    )
    summary.attrs.update(timing=ledger.attrs.get("timing", "unknown"), executable_pit=False)
    return summary
