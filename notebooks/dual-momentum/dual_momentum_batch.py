"""Pilot adapter for the two guided cash examples. No network activity at import."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import china_history as cn
import exchange_calendars as xc
import gem_history as us
import pandas as pd
from daily_inputs import china_request, gem_panel, gem_request
from joseph_api import resolve_auth
from symbol_admission import validate_universe
from symbol_identity import CHINA_POOL, GEM_POOL, internal, native

from joseph_pilot.strategies.gem.signals import select_holding


def load_inputs(provider_name):
    if provider_name == "cnequity":
        from joseph_dal_cnequity import CnequityProvider

        events = Path(os.environ["ETF_EVENTS"]).expanduser()
        provider = CnequityProvider(cne_bin=str(Path(sys.executable).with_name("cne")))
        days, excluded = china_request()
        rows = provider.daily(
            symbols=[native(s) for s in cn.SYMBOLS],
            days=days,
            excluded={(native(s), d) for s, d in excluded},
            cache_dir=events / "dal-cache",
        )
        raw = pd.DataFrame(rows).rename(columns={"date": "trade_date"})
        raw["symbol"] = raw.symbol.map(internal)
        return cn.history(raw, events)
    if provider_name != "tiingo":
        raise ValueError("Unknown lesson")
    sessions = xc.get_calendar("XNYS", start=us.START, end=us.END).sessions
    days, symbols = gem_request(sessions)
    from joseph_dal_tiingo import TiingoProvider

    auth = resolve_auth(TiingoProvider.auth, explicit={"token": os.environ["TIINGO_TOKEN"]})
    provider = TiingoProvider(auth)
    rows = provider.daily(symbols=symbols, days=days, include_actions=True)
    return gem_panel(rows, sessions)


class GEM:
    """Choose a single holding from month-end scores."""

    def __init__(self, factor, gate, rebalance_interval, roles):
        if (
            not isinstance(roles, dict)
            or set(roles) != {"us", "international", "bonds", "hurdle"}
            or not all(isinstance(value, str) for value in roles.values())
            or len(set(roles.values())) != len(roles)
        ):
            raise ValueError("Assign one distinct ETF to each GEM role")
        self.roles = roles
        if gate not in ("winner_gate", "us_gate"):
            raise ValueError("Unknown GEM gate")
        if type(rebalance_interval) is not int or rebalance_interval < 1:
            raise ValueError("Expected a positive interval in months")
        self.factor = factor
        self.gate = gate
        self.rebalance_interval = rebalance_interval

    def select(self, scores, day):
        roles = self.roles
        choice = select_holding(
            scores[roles["us"]],
            scores[roles["international"]],
            scores[roles["hurdle"]],
            mode=self.gate,
            period=str(day.date()),
        )
        return [roles[choice]]


def decisions(bars, dates, plans):
    """Mini requests weights by the preceding close, including on the first session."""
    from replay import cash_sessions

    calendar = bars.index.unique("date")
    prior = calendar[calendar.get_loc(dates[0]) - 1].date()
    callbacks = {}
    for name, plan in plans.items():
        orders = {d.date(): w for d, w in plan.items()}
        callbacks[name] = lambda previous, day, orders=orders: orders.get(previous)
    return list(cash_sessions(bars, dates)), prior, callbacks


def validate_cash_universe(config):
    """Admit internal symbols before accessing a calendar or provider."""
    daily = config["dal"]["sources"]["daily_bars"]
    if daily not in (["cnequity"], ["tiingo"]):
        raise ValueError("Unsupported sources for the guided dataset")
    validate_universe(
        [item["symbol"] for item in config["universe"]],
        {
            f"{i}:{role}": symbol
            for i, strategy in enumerate(config.get("strategies", []))
            for role, symbol in strategy.get("params", {}).get("roles", {}).items()
        },
        pool=CHINA_POOL if daily == ["cnequity"] else GEM_POOL,
        complete=daily == ["tiingo"],
    )
    if not config["universe"]:
        raise ValueError("Choose a nonempty universe")
    sources = config["dal"]["sources"]
    daily = sources["daily_bars"]
    if daily not in (["cnequity"], ["tiingo"]):
        raise ValueError("Unsupported sources for the guided dataset")
    provider = daily[0]
    china = provider == "cnequity"
    if sources != {
        "daily_bars": [provider],
        "trading_calendar": ["exchange_calendars"],
        "corporate_actions": ["archived_notices" if china else "tiingo"],
    }:
        raise ValueError("Unsupported sources for the guided dataset")
    start, end = pd.Timestamp(config["start"]), pd.Timestamp(config["end"])
    if not pd.Timestamp(cn.FIRST) <= start <= end <= pd.Timestamp(cn.END):
        raise ValueError("Choose dates within the evaluation period")
    calendar = xc.get_calendar("XSHG" if china else "XNYS", start=cn.START, end=cn.END)
    if calendar.sessions_in_range(start, end).empty:
        raise ValueError("No trading sessions in range")
    universe = config["universe"]
    symbols = [item["symbol"] for item in universe]
    if not symbols or any(item.get("role") is not None for item in universe):
        raise ValueError("Set GEM roles in strategy params and choose a nonempty universe")
    return True


def build(config, factors, strategies, portfolios):
    validate_cash_universe(config)
    from joseph_alpha.components import EqualWeight, Momentum, TopK, Volatility
    from joseph_alpha.portfolio import equal_weight
    provider = config["dal"]["sources"]["daily_bars"][0]
    china = provider == "cnequity"
    start, end = pd.Timestamp(config["start"]), pd.Timestamp(config["end"])
    accounts = {a["id"] for a in config["accounts"]}
    if (set(strategies) | accounts) & {"Equal weight", *cn.SYMBOLS, *GEM_POOL}:
        raise ValueError("Use distinct strategy and benchmark labels")
    if len({a["initial_capital"] for a in config["accounts"]}) != 1:
        raise ValueError("Use the same starting capital for all benchmark comparisons")
    symbols = [item["symbol"] for item in config["universe"]]

    first = next(iter(strategies.values()))
    trend = factors[first.factor]
    step = first.rebalance_interval
    if not isinstance(trend, Momentum) or any(
        not isinstance(rule, TopK if china else GEM)
        or rule.factor != first.factor
        or rule.rebalance_interval != step
        for rule in strategies.values()
    ):
        raise ValueError("Use one momentum screen and review schedule per benchmark")
    if not china and any(rule.roles != first.roles for rule in strategies.values()):
        raise ValueError("Use the same GEM roles for a common benchmark")
    for portfolio in portfolios.values():
        if not isinstance(portfolio, EqualWeight):
            risk = factors[portfolio.factor]
            if not china or not isinstance(risk, Volatility) or risk.lookback > trend.lookback:
                raise ValueError("Use a volatility window within the China momentum window")

    bars = load_inputs(provider)
    levels = bars.total.unstack()[symbols]
    dates = levels.loc[start:end].index
    if dates.empty:
        raise ValueError("No trading sessions in range")
    initial = levels.index.get_loc(dates[0]) - 1
    observations = levels if china else levels.groupby(levels.index.to_period("M")).tail(1)
    scores = observations.rolling(trend.lookback + 1).apply(trend.compute, raw=True)
    scores = scores.loc[(scores.index >= levels.index[initial]) & (scores.index < dates[-1])].iloc[
        ::step
    ]
    if scores.empty or (not china and scores.isna().any().any()):
        raise ValueError("No complete review or insufficient warm-up")
    available = scores.notna() if china else scores.drop(columns=first.roles["hurdle"]).notna()
    if not available.any(axis=1).all():
        raise ValueError("No eligible assets at review")

    plans = {name: {} for name in strategies}
    for day, row in scores.iterrows():
        for name, rule in strategies.items():
            selected = (
                rule.select(row.dropna().to_dict(), granularity="asset")
                if china
                else rule.select(row, day)
            )
            portfolio = portfolios[name]
            vols = {}
            if portfolio.factor:
                risk = factors[portfolio.factor]
                vols = {
                    s: risk.compute(levels.loc[:day, s].tail(risk.lookback + 1).tolist())
                    for s in selected
                }
            plans[name][day] = portfolio.allocate(selected, vols)

    plans["Equal weight"] = {
        day: equal_weight(list(row.index[row])) for day, row in available.iterrows()
    }
    for symbol in available.columns[available.any()]:
        entry = available.index[available[symbol]][0]
        plans[symbol] = {entry: {symbol: 1.0}}
    return decisions(bars, dates, plans)


build.validate_cash_universe = validate_cash_universe

STRATEGIES = {"GEM": GEM}
DAILY_INPUTS = {"cnequity": build, "tiingo": build}
