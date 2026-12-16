"""Pilot adapter for the two guided cash examples. No network activity at import."""

import os
import sys
from pathlib import Path

import china_history as cn
import exchange_calendars as xc
import gem_history as us
import pandas as pd
from daily_inputs import china_request, gem_panel, gem_request
from joseph_alpha.factors import momentum, volatility
from joseph_alpha.portfolio import equal_weight, inverse_volatility_weight, positive_top_k
from joseph_api import resolve_auth
from joseph_mini.cash_cli import CashBatchInput
from joseph_mini.cash_weights import CashAccountPlan
from replay import cash_sessions

from joseph_pilot.strategies.gem.signals import select_holding


def load_inputs(market):
    if market == "china":
        from joseph_dal_cnequity import CnequityProvider

        events = Path(os.environ["ETF_EVENTS"]).expanduser()
        provider = CnequityProvider(cne_bin=str(Path(sys.executable).with_name("cne")))
        days, excluded = china_request()
        rows = provider.daily(
            symbols=cn.SYMBOLS, days=days, excluded=excluded, cache_dir=events / "dal-cache"
        )
        return cn.history(pd.DataFrame(rows).rename(columns={"date": "trade_date"}), events)
    if market != "gem":
        raise ValueError("Unknown lesson")
    sessions = xc.get_calendar("XNYS", start=us.START, end=us.END).sessions
    days, symbols = gem_request(sessions)
    from joseph_dal_tiingo import TiingoProvider

    auth = resolve_auth(TiingoProvider.auth, explicit={"token": os.environ["TIINGO_TOKEN"]})
    provider = TiingoProvider(auth)
    rows = provider.daily(symbols=symbols, days=days, include_actions=True)
    return gem_panel(rows, sessions)


def china_weights(levels, signal_dates, lookback, risk_window):
    """Compute each target only from information through the review close."""
    plans = {"Rotation": {}, "Top2 equal": {}, "Top2 inverse vol": {}}
    for day in signal_dates:
        history = levels.loc[:day]
        scores = [
            (s, momentum(series.tolist()))
            for s, series in history.tail(lookback + 1).items()
            if len(series) == lookback + 1 and series.notna().all()
        ]
        selected = positive_top_k(scores, 2)
        risk = {s: volatility(history[s].tail(risk_window + 1).tolist()) for s in selected}
        plans["Rotation"][day] = equal_weight(selected[:1])
        plans["Top2 equal"][day] = equal_weight(selected)
        plans["Top2 inverse vol"][day] = inverse_volatility_weight(selected, risk)
    return plans


def account_input(bars, dates, plans, capital, fee_bp):
    calendar = bars.index.unique("date")
    prior = calendar[calendar.get_loc(dates[0]) - 1].date()
    accounts = {}
    for name, plan in plans.items():
        orders = {d.date(): w for d, w in plan.items()}
        accounts[name] = CashAccountPlan(
            prior, capital, fee_bp, lambda previous, day, orders=orders: orders.get(previous)
        )
    return CashBatchInput(list(cash_sessions(bars, dates)), accounts)


def build(config):
    """Create independent plans sharing one verified dataset per CLI invocation."""
    market = config["market"]
    alpha = config["alpha"]
    if str(config["start"]) != "2015-01-01" or str(config["end"]) != "2024-12-31":
        raise ValueError("This lesson uses a fixed decade and warm-up")
    if (
        market not in ("china", "gem")
        or config["provider"] != {"china": "cnequity", "gem": "tiingo"}[market]
    ):
        raise ValueError("Unexpected lesson or provider")
    if market == "china":
        portfolios = alpha["portfolios"]
        if (
            not isinstance(portfolios, list)
            or not portfolios
            or portfolios[0] != "Rotation"
            or not set(portfolios) <= {"Rotation", "Top2 equal", "Top2 inverse vol"}
        ):
            raise ValueError("Start with Rotation and optionally include Top2 portfolios")
        if not (
            2 <= alpha["volatility_sessions"] <= alpha["momentum_sessions"] <= 240
            and alpha["review_sessions"] > 0
        ):
            raise ValueError("Check review interval and available history")
    elif alpha["momentum_months"] not in (6, 12):
        raise ValueError("Expected a 6 or 12 month lookback")
    bars = load_inputs(market)
    levels = bars.total.unstack()
    dates = levels.loc["2015":].index
    initial = levels.index.get_loc(dates[0]) - 1
    if market == "china":
        levels = levels[cn.SYMBOLS]
        signals = levels.index[initial : -1 : alpha["review_sessions"]]
        plans = china_weights(
            levels, signals, alpha["momentum_sessions"], alpha["volatility_sessions"]
        )
        plans = {name: plans[name] for name in portfolios}
        available = (
            levels.pct_change(alpha["momentum_sessions"], fill_method=None).loc[signals].notna()
        )
    else:
        ends = levels.groupby(levels.index.to_period("M")).tail(1)
        scores = (
            ends.rolling(alpha["momentum_months"] + 1)
            .apply(momentum, raw=True)
            .loc[levels.index[initial] :]
            .iloc[:-1]
        )
        mapping = {"us": "SPY", "international": "ACWX", "bonds": "AGG"}
        plans = {"Rotation": {}}
        for day, row in scores.iterrows():
            choice = select_holding(
                row.SPY, row.ACWX, row.BIL, mode="us_gate", period=str(day.date())
            )
            plans["Rotation"][day] = equal_weight([mapping[choice]])
        available = pd.DataFrame(True, index=scores.index, columns=["SPY", "ACWX", "AGG"])
    plans["Equal weight"] = {
        day: equal_weight(list(row.index[row])) for day, row in available.iterrows()
    }
    for symbol in available:
        first = available.index[available[symbol]][0]
        plans[symbol] = {first: {symbol: 1.0}}
    return account_input(bars, dates, plans, config["account"]["initial_capital"], config["fee_bp"])
