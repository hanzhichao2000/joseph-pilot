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


def china_weights(levels, signal_dates, alpha):
    """Build named allocations from the parameters in the lesson YAML."""
    lookback = alpha["momentum_sessions"]
    risk_window = alpha["volatility_sessions"]
    plans = {name: {} for name in alpha["strategies"]}
    for day in signal_dates:
        history = levels.loc[:day]
        scores = [
            (symbol, momentum(series.tolist()) - alpha["minimum_return"])
            for symbol, series in history.tail(lookback + 1).items()
            if len(series) == lookback + 1 and series.notna().all()
        ]
        for name, spec in alpha["strategies"].items():
            selected = positive_top_k(scores, spec["k"])
            if spec["weighting"] == "equal":
                target = equal_weight(selected)
            elif spec["weighting"] == "inverse_volatility":
                risk = {s: volatility(history[s].tail(risk_window + 1).tolist()) for s in selected}
                target = inverse_volatility_weight(selected, risk)
            else:
                raise ValueError("Unknown portfolio weighting")
            plans[name][day] = target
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
    start, end = pd.Timestamp(config["start"]), pd.Timestamp(config["end"])
    if (
        market not in ("china", "gem")
        or config["provider"] != {"china": "cnequity", "gem": "tiingo"}[market]
    ):
        raise ValueError("Unexpected lesson or provider")
    if not pd.Timestamp(cn.FIRST) <= start <= end <= pd.Timestamp(cn.END):
        raise ValueError("Choose dates within the evaluation period")
    strategies = alpha["strategies"]
    if not strategies or set(strategies) & {"Equal weight", *cn.SYMBOLS, *us.VENUES}:
        raise ValueError("Use distinct strategy and benchmark labels")
    if market == "china":
        universe = alpha["universe"]
        if (
            not universe
            or len(set(universe)) != len(universe)
            or not set(universe) <= set(cn.SYMBOLS)
        ):
            raise ValueError("Choose distinct funds from the China dataset")
        if (
            not 2 <= alpha["volatility_sessions"] <= alpha["momentum_sessions"]
            or alpha["review_sessions"] < 1
        ):
            raise ValueError("Check trading interval and lookbacks")
    else:
        roles = alpha["assets"]
        if set(roles) != {"us", "international", "bonds", "hurdle"} or set(roles.values()) != set(
            us.VENUES
        ):
            raise ValueError("Assign one distinct ETF to each GEM role")
        if alpha["momentum_months"] < 1 or alpha["review_months"] < 1:
            raise ValueError("Expected positive month counts")
    bars = load_inputs(market)
    levels = bars.total.unstack()
    dates = levels.loc[start:end].index
    if dates.empty:
        raise ValueError("No trading sessions in range")
    initial = levels.index.get_loc(dates[0]) - 1
    if market == "china":
        if initial < alpha["momentum_sessions"]:
            raise ValueError("Insufficient warm-up for momentum")
        levels = levels[universe]
        signals = levels.index[initial : initial + len(dates) : alpha["review_sessions"]]
        plans = china_weights(levels, signals, alpha)
        available = (
            levels.pct_change(alpha["momentum_sessions"], fill_method=None).loc[signals].notna()
        )
    else:
        ends = levels.groupby(levels.index.to_period("M")).tail(1)
        scores = ends.rolling(alpha["momentum_months"] + 1).apply(momentum, raw=True)
        scores = scores.loc[
            (scores.index >= levels.index[initial]) & (scores.index < dates[-1])
        ].iloc[:: alpha["review_months"]]
        if scores.empty or scores.isna().any().any():
            raise ValueError("No complete GEM review or insufficient warm-up")
        plans = {name: {} for name in strategies}
        for day, row in scores.iterrows():
            for name, spec in strategies.items():
                choice = select_holding(
                    row[roles["us"]],
                    row[roles["international"]],
                    row[roles["hurdle"]],
                    mode=spec["gate"],
                    period=str(day.date()),
                )
                plans[name][day] = equal_weight([roles[choice]])
        investable = [roles[k] for k in ("us", "international", "bonds")]
        available = pd.DataFrame(True, index=scores.index, columns=investable)
    if not available.any(axis=1).all():
        raise ValueError("No eligible assets at review")
    plans["Equal weight"] = {
        day: equal_weight(list(row.index[row])) for day, row in available.iterrows()
    }
    for symbol in available.columns[available.any()]:
        first = available.index[available[symbol]][0]
        plans[symbol] = {first: {symbol: 1.0}}
    return account_input(bars, dates, plans, config["account"]["initial_capital"], config["fee_bp"])
